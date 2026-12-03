from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi import Path as PathParameter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from clinicalquery.agent import AgentSettings, FollowupWriteError, open_agent
from clinicalquery.config import DISCLAIMER

STATIC = Path(__file__).parent / "static"


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: StrictBool


def create_app(settings: AgentSettings, *, model=None, demo: bool = False) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with open_agent(settings, model=model, mode="demo" if demo else None) as agent:
            app.state.agent = agent
            yield

    app = FastAPI(title="ClinicalQuery", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "mode": "demo" if demo else "live"}

    @app.post("/api/chat")
    async def chat(body: ChatRequest, request: Request) -> dict:
        result = await request.app.state.agent.ask(body.message)
        return {**result, "mode": "demo" if demo else "live", "disclaimer": DISCLAIMER}

    @app.post("/api/threads/{thread_id}/approval")
    async def approval(
        thread_id: Annotated[str, PathParameter(pattern=r"^[a-zA-Z0-9_-]{1,64}$")],
        body: ApprovalRequest,
        request: Request,
    ) -> dict:
        try:
            result = await request.app.state.agent.resume(thread_id, approved=body.approved)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except FollowupWriteError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return {**result, "mode": "demo" if demo else "live", "disclaimer": DISCLAIMER}

    return app
