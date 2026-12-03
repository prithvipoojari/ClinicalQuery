from contextlib import asynccontextmanager

from fastapi.testclient import TestClient

from clinicalquery import api
from clinicalquery.agent import AgentSettings


class TestAgent:
    __test__ = False

    async def ask(self, message):
        return {"status": "approval_required", "thread_id": "test-thread", "answer": message}

    async def resume(self, thread_id, *, approved):
        if thread_id != "test-thread":
            raise ValueError("No approval is pending.")
        return {"status": "answered", "approved": approved}


def test_approval_endpoint_requires_an_explicit_boolean(monkeypatch):
    @asynccontextmanager
    async def open_test_agent(settings, *, model, mode):
        yield TestAgent()

    monkeypatch.setattr(api, "open_agent", open_test_agent)
    with TestClient(
        api.create_app(AgentSettings(), demo=True), base_url="http://localhost"
    ) as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/api/health").json() == {"status": "ok", "mode": "demo"}
        assert client.get("/api/health", headers={"Host": "example.test"}).status_code == 400
        assert client.post("/api/chat", json={"message": "   "}).status_code == 422
        proposed = client.post("/api/chat", json={"message": " flag a patient "})
        assert proposed.json()["answer"] == "flag a patient"
        assert proposed.json()["mode"] == "demo"
        route = "/api/threads/test-thread/approval"
        assert client.post(route, json={"approved": "true"}).status_code == 422
        assert client.post(route, json={"approved": True, "reason": "new"}).status_code == 422
        assert client.post(route, json={"approved": False}).json()["approved"] is False
        assert (
            client.post(route.replace("test-thread", "other"), json={"approved": True}).status_code
            == 409
        )
