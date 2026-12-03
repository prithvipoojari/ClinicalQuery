"""Optional Langfuse spans for graph runs, model generations, and tools."""

import os
from contextlib import contextmanager

from clinicalquery.agent_policy import PROMPT_VERSION


class AgentTracing:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.client = None
        if os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"):
            from langfuse import get_client

            self.client = get_client()

    @contextmanager
    def observe(self, name: str, as_type: str = "span", *, thread_id: str | None = None, **kwargs):
        if self.client is None:
            yield None
            return

        if thread_id is not None:
            kwargs["trace_context"] = {"trace_id": self.client.create_trace_id(seed=thread_id)}
            kwargs["metadata"] = {"thread_id": thread_id, "mode": self.mode}
        with self.client.start_as_current_observation(
            name=name, as_type=as_type, version=PROMPT_VERSION, **kwargs
        ) as observation:
            yield observation

    def flush(self) -> None:
        if self.client is not None:
            self.client.flush()
