"""Bounded LangGraph agent with MCP tools and durable follow-up approvals."""

import asyncio
import json
import math
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from time import perf_counter
from typing import Any, Protocol, TypedDict
from uuid import uuid4

import duckdb
from fastmcp import Client
from fastmcp.exceptions import ToolError
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

from clinicalquery.agent_policy import (
    GUIDELINE_PROMPT,
    OLLAMA_COHORT_PROMPT,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    has_followup_intent,
    parse_final_answer,
    refusal_for,
)
from clinicalquery.config import DISCLAIMER
from clinicalquery.mcp_server import create_server
from clinicalquery.tools import write_followup
from clinicalquery.tracing import AgentTracing

DEFAULT_MODEL = "gemini-3.8-flash"
READ_TOOLS = {"get_schema", "run_readonly_sql", "get_patient_summary"}
APPROVAL_TOOL = "flag_for_followup"
GUIDELINE_TOOL = "search_guidelines"


class FollowupWriteError(RuntimeError):
    """An approved follow-up could not be confirmed."""


@dataclass(frozen=True)
class AgentSettings:
    db_path: Path = Path("data/clinicalquery.duckdb")
    actions_db_path: Path = Path("data/actions.duckdb")
    checkpoint_path: Path = Path("data/checkpoints.sqlite")
    model_name: str = DEFAULT_MODEL
    model_provider: str = "gemini"
    max_steps: int = 9
    mcp_url: str | None = None
    input_cost_per_million: float | None = None
    output_cost_per_million: float | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.max_steps <= 30:
            raise ValueError("Set the agent step limit between 1 and 30.")
        rates = (self.input_cost_per_million, self.output_cost_per_million)
        if any(rate is not None and (not math.isfinite(rate) or rate < 0) for rate in rates):
            raise ValueError("Token price rates must be finite, nonnegative USD values.")
        for left, right in combinations(
            (self.db_path, self.actions_db_path, self.checkpoint_path), 2
        ):
            if left.resolve() == right.resolve() or (
                left.exists() and right.exists() and left.samefile(right)
            ):
                raise ValueError(
                    "Use separate files for patient records, actions, and checkpoints."
                )


class BoundModel(Protocol):
    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage: ...


class ToolCallingModel(Protocol):
    def bind_tools(self, tools: list[dict[str, Any]]) -> BoundModel: ...


class GraphState(TypedDict, total=False):
    question: str
    messages: list[BaseMessage]
    steps: int
    model_calls: int
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float | None
    tool_calls: list[dict[str, Any]]
    status: str
    answer: str
    columns: list[str]
    rows: list[list[Any]]
    citations: list[dict[str, str]]
    approval: dict[str, str] | None
    approved_to_write: bool
    action: dict[str, Any]


def _model(settings: AgentSettings) -> ToolCallingModel:
    if settings.model_provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.model_name,
            base_url=os.environ.get("OLLAMA_BASE_URL"),
            temperature=0,
            reasoning=False,
            num_ctx=8192,
        )
    if settings.model_provider != "gemini":
        raise ValueError("Choose the gemini or ollama model provider.")
    if not (os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")):
        raise ValueError("Set GEMINI_API_KEY or GOOGLE_API_KEY before running the Gemini agent.")

    from langchain_google_genai import ChatGoogleGenerativeAI

    options = {"thinking_level": "low"} if settings.model_name.startswith("gemini-3.") else {}
    return ChatGoogleGenerativeAI(
        model=settings.model_name, vertexai=False, max_retries=1, **options
    )


def _accumulate(previous: float | None, current: float | None) -> float | None:
    return None if previous is None or current is None else previous + current


def _ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 2)


def _guideline_citations(calls: list[dict]) -> list[dict[str, str]]:
    results = [
        call["output"]
        for call in calls
        if call["name"] == GUIDELINE_TOOL and call["status"] == "ok"
    ]
    if not results:
        return []

    from clinicalquery.guidelines import GUIDELINE_EXCERPTS

    citations = {}
    for result in results:
        matches = result.get("matches")
        if not isinstance(matches, list):
            continue
        for match in matches:
            if not isinstance(match, dict):
                continue
            url = match.get("url")
            if isinstance(url, str) and match == GUIDELINE_EXCERPTS.get(url):
                citations[url] = match
    return list(citations.values())


def _has_evidence(final: dict, calls: list[dict], citations: list[dict]) -> bool:
    if not final["columns"] and citations:
        return True
    for call in calls:
        if call["status"] != "ok":
            continue
        if not final["columns"] and call["name"] == "get_patient_summary":
            return True
        if call["name"] == "run_readonly_sql":
            output = call["output"]
            if output.get("columns") == final["columns"] and json.dumps(
                output.get("rows")
            ) == json.dumps(final["rows"]):
                return True
    return False


def _render_sql_result(calls: list[dict]) -> dict | None:
    if not calls or calls[-1]["name"] != "run_readonly_sql" or calls[-1]["status"] != "ok":
        return None
    result = calls[-1]["output"]
    columns, rows = result["columns"], result["rows"]
    if not rows:
        answer = "The SQL query returned no matching rows."
    elif len(rows) == len(columns) == 1 and rows[0][0] is not None:
        answer = f"The SQL result is {rows[0][0]}."
    else:
        unit = "row" if len(rows) == 1 else "rows"
        answer = f"The SQL query returned {len(rows)} {unit}."
    if result["truncated"]:
        answer += " The result was capped."
    return {"status": "answered", "answer": answer, "columns": columns, "rows": rows}


class AgentNodes:
    def __init__(
        self,
        settings: AgentSettings,
        model: BoundModel,
        client: Client,
        tracer: AgentTracing,
        allowed_names: set[str],
    ) -> None:
        self.settings = settings
        self.model = model
        self.client = client
        self.tracer = tracer
        self.allowed_names = allowed_names

    def policy(self, state: GraphState) -> GraphState:
        with self.tracer.observe("request-policy", "guardrail") as span:
            reason = refusal_for(state["question"])
            if span:
                span.update(output={"allowed": reason is None})
        return {"status": "refused", "answer": reason} if reason else {}

    def cost(self, usage: dict | None) -> dict[str, float] | None:
        if not usage:
            return None
        input_rate = self.settings.input_cost_per_million
        output_rate = self.settings.output_cost_per_million
        if input_rate is None or output_rate is None:
            return None
        input_cost = usage["input_tokens"] * input_rate / 1_000_000
        output_cost = usage["output_tokens"] * output_rate / 1_000_000
        return {"input": input_cost, "output": output_cost, "total": input_cost + output_cost}

    async def call_model(self, state: GraphState) -> GraphState:
        update = {
            "steps": state.get("steps", 0) + 1,
            "model_calls": state.get("model_calls", 0) + 1,
        }
        with (
            self.tracer.observe("model-step", "chain"),
            self.tracer.observe(
                "model-generate", "generation", model=self.settings.model_name
            ) as span,
        ):
            try:
                # The local runner may need to load and warm the model before its first token.
                timeout = 150 if self.settings.model_provider == "ollama" else 45
                async with asyncio.timeout(timeout):
                    response = await self.model.ainvoke(state["messages"])
            except Exception as error:  # noqa: BLE001 - Provider and injected model boundary.
                if span:
                    span.update(level="ERROR", status_message=type(error).__name__)
                return {
                    **update,
                    "input_tokens": None,
                    "output_tokens": None,
                    "estimated_cost_usd": None,
                    "status": "error",
                    "answer": (
                        "The model request timed out."
                        if isinstance(error, TimeoutError)
                        else "The model request failed. Check your provider settings or try again."
                    ),
                }

            usage = response.usage_metadata
            cost = self.cost(usage)
            if span:
                span.update(
                    output={"tool_calls": response.tool_calls, "has_text": bool(response.text)},
                    usage_details=(
                        {"input": usage["input_tokens"], "output": usage["output_tokens"]}
                        if usage
                        else None
                    ),
                    cost_details=cost,
                )
            update.update(
                messages=[*state["messages"], response],
                input_tokens=_accumulate(
                    state.get("input_tokens", 0), usage.get("input_tokens") if usage else None
                ),
                output_tokens=_accumulate(
                    state.get("output_tokens", 0), usage.get("output_tokens") if usage else None
                ),
                estimated_cost_usd=_accumulate(
                    state.get("estimated_cost_usd", 0), cost["total"] if cost else None
                ),
            )

        if response.invalid_tool_calls or len(response.tool_calls) > 1:
            return {
                **update,
                "status": "error",
                "answer": "The model returned an invalid tool request.",
            }
        if response.tool_calls:
            return update
        calls = state.get("tool_calls", [])
        try:
            final = parse_final_answer(response.text)
        except (TypeError, ValueError):
            final = None
        use_sql_result = (
            final.get("use_sql_result", False)
            if final is not None
            else self.settings.model_provider == "ollama"
        )
        if use_sql_result:
            final = _render_sql_result(calls)
            with self.tracer.observe("format-sql-result", "chain") as span:
                if span and final is not None:
                    span.update(output={"row_count": len(final["rows"])})
        if final is None:
            return {
                **update,
                "status": "error",
                "answer": "The model did not return a valid grounded response.",
            }

        citations = _guideline_citations(calls) if final["status"] == "answered" else []
        if final["status"] == "answered" and not _has_evidence(final, calls, citations):
            return {
                **update,
                "status": "error",
                "answer": "The answer could not be verified against the tool results.",
            }
        return {**update, **final, "citations": citations}

    async def dispatch_tool(self, state: GraphState) -> GraphState:
        call = state["messages"][-1].tool_calls[0]
        name, arguments = call["name"], call["args"]
        started = perf_counter()
        proposal = None
        error = None
        data = None
        with (
            self.tracer.observe("tool-step", "chain"),
            self.tracer.observe(name, "tool", input=arguments) as span,
        ):
            try:
                if name not in self.allowed_names:
                    raise ToolError("This tool is outside ClinicalQuery's allowed capabilities.")
                if name == APPROVAL_TOOL and not has_followup_intent(state["question"]):
                    raise ToolError("A follow-up flag requires an explicit user request.")
                async with asyncio.timeout(20):
                    result = await self.client.call_tool(name, arguments)
                data = result.structured_content
                if result.is_error or not isinstance(data, dict):
                    raise ToolError("The MCP tool did not return a valid response.")
                if name == APPROVAL_TOOL:
                    proposal = self._proposal(data, arguments)
            except ToolError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - MCP transports can fail independently.
                error = f"The MCP tool request failed ({type(exc).__name__})."

            if span:
                if error:
                    span.update(level="ERROR", status_message=error)
                else:
                    span.update(output=data)

        record = {
            "name": name,
            "arguments": arguments,
            "status": "error" if error else "ok",
            "output": None if error else data,
            "error": error,
            "latency_ms": _ms(started),
        }
        update = {
            "steps": state["steps"] + 1,
            "tool_calls": [*state.get("tool_calls", []), record],
        }
        if proposal is not None:
            return {**update, "approval": proposal}
        if name == "get_schema" and arguments.get("overview") is True and not error and data:
            overview = data.get("overview")
            if isinstance(overview, dict) and "columns" in overview and "rows" in overview:
                return {
                    **update,
                    "status": "answered",
                    "answer": "The Synthea dataset contains these types of synthetic records.",
                    "columns": overview["columns"],
                    "rows": overview["rows"],
                }
        if name == "run_readonly_sql" and arguments.get("return_result") is True:
            final = _render_sql_result(update["tool_calls"])
            if final is not None:
                return {**update, **final}

        payload = {"error": error} if error else data
        tool_message = ToolMessage(
            content=json.dumps({"untrusted_record_data": payload}),
            tool_call_id=call["id"],
            name=name,
        )
        return {**update, "messages": [*state["messages"], tool_message]}

    @staticmethod
    def _proposal(data: dict, arguments: dict) -> dict[str, str]:
        proposed = {key: data.get(key) for key in ("patient_id", "reason")}
        if data.get("status") != "approval_required" or proposed != arguments:
            raise ToolError("The MCP tool returned an inconsistent follow-up proposal.")
        return {"action_id": uuid4().hex, **proposed}

    async def approve(self, state: GraphState) -> GraphState:
        proposal = state["approval"]
        # The proposal has already been saved by the preceding node. Only the decision can resume it.
        with self.tracer.observe("followup-approval-gate", "guardrail", input=proposal) as span:
            if span:
                span.update(output={"requires_human_decision": True})
        approved = interrupt(proposal)
        with self.tracer.observe("followup-decision", "guardrail", input=proposal) as span:
            if span:
                span.update(output={"approved": approved is True})

        if approved is not True:
            return {
                "approval": None,
                "status": "answered",
                "answer": "Follow-up declined.",
                "action": {**proposal, "status": "declined"},
            }
        return {"approved_to_write": True}

    async def record_approved_followup(self, state: GraphState) -> GraphState:
        proposal = state["approval"]
        with self.tracer.observe("write-approved-followup", "tool", input=proposal) as span:
            try:
                action = await asyncio.to_thread(
                    write_followup,
                    self.settings.actions_db_path,
                    proposal["action_id"],
                    proposal["patient_id"],
                    proposal["reason"],
                )
            except (OSError, ValueError, duckdb.Error) as error:
                if span:
                    span.update(level="ERROR", status_message=type(error).__name__)
                raise FollowupWriteError(
                    "Could not confirm the approved follow-up. Retry the same decision."
                ) from None
            if span:
                span.update(output=action)
        return {
            "approval": None,
            "status": "answered",
            "answer": f"Approved follow-up recorded for synthetic patient {proposal['patient_id']}.",
            "action": action,
        }

    def limit(self, _state: GraphState) -> GraphState:
        with self.tracer.observe("step-limit", "guardrail") as span:
            if span:
                span.update(output={"max_steps": self.settings.max_steps})
        return {
            "status": "error",
            "answer": f"The agent reached its {self.settings.max_steps}-step limit.",
        }

    def route_after_model(self, state: GraphState) -> str:
        if state.get("status"):
            return END
        return "limit" if state["steps"] >= self.settings.max_steps else "tool"

    def route_after_tool(self, state: GraphState) -> str:
        if state.get("approval"):
            return "approval"
        if state.get("status"):
            return END
        return "limit" if state["steps"] >= self.settings.max_steps else "model"

    def compile(self, checkpointer: AsyncSqliteSaver) -> CompiledStateGraph:
        graph = StateGraph(GraphState)
        graph.add_node("policy", self.policy)
        graph.add_node("model", self.call_model)
        graph.add_node("tool", self.dispatch_tool)
        graph.add_node("approval", self.approve)
        graph.add_node("record_followup", self.record_approved_followup)
        graph.add_node("limit", self.limit)
        graph.add_edge(START, "policy")
        graph.add_conditional_edges(
            "policy", lambda state: END if state.get("status") else "model", [END, "model"]
        )
        graph.add_conditional_edges("model", self.route_after_model, [END, "tool", "limit"])
        graph.add_conditional_edges(
            "tool", self.route_after_tool, [END, "approval", "model", "limit"]
        )
        graph.add_conditional_edges(
            "approval",
            lambda state: "record_followup" if state.get("approved_to_write") else END,
            ["record_followup", END],
        )
        graph.add_edge("record_followup", END)
        graph.add_edge("limit", END)
        return graph.compile(checkpointer=checkpointer)


class ClinicalQueryAgent:
    def __init__(
        self,
        graph: CompiledStateGraph,
        settings: AgentSettings,
        tracer: AgentTracing,
        system_prompt: str,
    ) -> None:
        self.graph = graph
        self.settings = settings
        self.tracer = tracer
        self.system_prompt = system_prompt
        self._run_lock = asyncio.Lock()

    def _config(self, thread_id: str) -> RunnableConfig:
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": self.settings.max_steps + 5,
        }

    def _result(self, state: dict, thread_id: str, started: float) -> dict[str, Any]:
        approval = state.get("approval")
        return {
            "thread_id": thread_id,
            "mode": self.tracer.mode,
            "model": self.settings.model_name,
            "prompt_version": PROMPT_VERSION,
            "status": "approval_required" if approval else state["status"],
            "answer": state.get("answer", "Human approval is required for this follow-up."),
            "disclaimer": DISCLAIMER,
            "approval": approval,
            "action": state.get("action"),
            "columns": state.get("columns", []),
            "rows": state.get("rows", []),
            "citations": state.get("citations", []),
            "tool_calls": state.get("tool_calls", []),
            "steps": state.get("steps", 0),
            "model_calls": state.get("model_calls", 0),
            "input_tokens": state.get("input_tokens"),
            "output_tokens": state.get("output_tokens"),
            "estimated_cost_usd": state.get("estimated_cost_usd"),
            "latency_ms": _ms(started),
        }

    async def ask(self, question: str, *, thread_id: str | None = None) -> dict[str, Any]:
        if not question.strip() or len(question) > 4_000:
            raise ValueError("Provide a question between 1 and 4,000 characters.")
        started = perf_counter()
        thread_id = thread_id or uuid4().hex
        config = self._config(thread_id)
        async with self._run_lock:
            if (await self.graph.aget_state(config)).values:
                raise ValueError(
                    "This thread already exists. Use a fresh thread for a new question."
                )
            with self.tracer.observe(
                "clinicalquery-ask", "agent", thread_id=thread_id, input={"question": question}
            ) as span:
                state = await self.graph.ainvoke(
                    {
                        "question": question,
                        "messages": [SystemMessage(self.system_prompt), HumanMessage(question)],
                    },
                    config,
                    durability="sync",
                )
                result = self._result(state, thread_id, started)
                if result["approval"]:
                    with self.tracer.observe(
                        "followup-paused", "guardrail", input=result["approval"]
                    ) as pause:
                        if pause:
                            pause.update(output={"status": "approval_required"})
                if span:
                    span.update(output=result)
                return result

    async def resume(self, thread_id: str, *, approved: bool) -> dict[str, Any]:
        if type(approved) is not bool:
            raise ValueError("An explicit true or false approval decision is required.")
        started = perf_counter()
        config = self._config(thread_id)
        async with self._run_lock:
            snapshot = await self.graph.aget_state(config)
            decision = snapshot.values.get("action")
            if decision:
                if (decision["status"] == "approved") != approved:
                    raise ValueError("This follow-up approval has already been decided.")
                return self._result(snapshot.values, thread_id, started)
            if snapshot.values.get("approved_to_write"):
                if not approved:
                    raise ValueError("This follow-up approval has already been decided.")
                command = None
            elif snapshot.interrupts:
                command = Command(resume=approved)
            else:
                raise ValueError("No follow-up approval is pending on this thread.")

            with self.tracer.observe(
                "clinicalquery-resume", "agent", thread_id=thread_id, input={"approved": approved}
            ) as span:
                state = await self.graph.ainvoke(command, config, durability="sync")
                result = self._result(state, thread_id, started)
                if span:
                    span.update(output=result)
                return result


@asynccontextmanager
async def open_agent(
    settings: AgentSettings,
    *,
    model: ToolCallingModel | None = None,
    mcp_client: Client | None = None,
    mode: str | None = None,
) -> AsyncIterator[ClinicalQueryAgent]:
    """Own the MCP connection and SQLite checkpointer for one local agent process."""
    tracer = AgentTracing(mode or ("replay" if model is not None else "live"))
    model = model if model is not None else _model(settings)
    settings.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    client = mcp_client or Client(settings.mcp_url or create_server(settings.db_path))
    allowed_names = READ_TOOLS | {APPROVAL_TOOL}
    try:
        async with (
            client,
            AsyncSqliteSaver.from_conn_string(str(settings.checkpoint_path)) as saver,
        ):
            available = {tool.name: tool for tool in await client.list_tools()}
            missing = allowed_names - available.keys()
            if missing:
                raise ValueError(
                    f"The ClinicalQuery MCP server is missing tools: {sorted(missing)}"
                )
            system_prompt = SYSTEM_PROMPT
            if settings.model_provider == "ollama":
                system_prompt += OLLAMA_COHORT_PROMPT
            if GUIDELINE_TOOL in available:
                allowed_names.add(GUIDELINE_TOOL)
                system_prompt += GUIDELINE_PROMPT
            tool_schemas = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description or "",
                        "parameters": tool.input_schema,
                    },
                }
                for name, tool in available.items()
                if name in allowed_names
            ]
            nodes = AgentNodes(
                settings, model.bind_tools(tool_schemas), client, tracer, allowed_names
            )
            yield ClinicalQueryAgent(nodes.compile(saver), settings, tracer, system_prompt)
    finally:
        if tracer.client is not None:
            await asyncio.to_thread(tracer.flush)
