import json

from fastapi.testclient import TestClient

from autopilot import Autopilot
from claude_local import model_rows
from codex_cli import DirectProblem
from dispatch import connect
from main import create_app
from test_autopilot import FakeGitHub
from test_main import KEY, wait_for
from test_multi_provider import FakeClaude, ReviewingCodex, start
from test_phase2 import OWNER, OWNER_AUTH

CLAUDE_ROWS = model_rows({"models": [
    {"value": "default", "resolvedModel": "claude-sonnet-9", "displayName": "Default (recommended)",
     "description": "Sonnet 9", "supportsEffort": True, "supportedEffortLevels": ["low", "medium", "high"]},
    {"value": "haiku", "resolvedModel": "claude-haiku-9", "displayName": "Haiku", "description": "Fastest",
     "supportsEffort": True, "supportedEffortLevels": ["low", "medium"]},
    {"value": "opus", "resolvedModel": "claude-opus-9", "displayName": "Opus", "supportsEffort": True,
     "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"]}]})


class CatalogCodex(ReviewingCodex):
    async def discover(self, operation, cursor=None, **_):
        assert operation == "models"
        return {"models": [{"id": "gpt-small", "title": "Small", "is_default": True, "efforts": ["low"]},
                           {"id": "gpt-large", "title": "Large", "is_default": False, "efforts": []}], "next_cursor": None}


class CatalogClaude(FakeClaude):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.offline, self.unknown = False, set()

    async def discover(self, operation, cursor=None, **_):
        if self.offline:
            raise OSError("role down")
        return {"models": CLAUDE_ROWS, "next_cursor": None, "account": {"subscription": "max", "api_provider": "firstParty"}}

    async def project_send(self, environment, session, model, prompt, remember, effort=None):
        if model in self.unknown:
            self.calls.append({"session": session, "model": model, "effort": effort, "prompt": prompt})
            raise DirectProblem("model_unavailable")
        outcome = await super().project_send(environment, session, model, prompt, remember, effort=effort)
        resolved = next((r["resolved"] for r in CLAUDE_ROWS if r["id"] == (model or "default")), None)
        return dict(outcome, confirmed_model=resolved, configured_model=resolved, models=[resolved])


def relay(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, claude = CatalogCodex(), CatalogClaude()
    pilot = Autopilot(path, codex, FakeGitHub(), claude=claude, poll=0.01, backoff=0)
    return TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)), pilot, codex, claude


def test_catalogs_are_per_provider_with_sources_tags_and_fallbacks(tmp_path):
    client, pilot, _, claude = relay(tmp_path)
    with client:
        codex_rows = client.get("/projects/providers/codex/models", headers=OWNER_AUTH).json()
        claude_cat = client.get("/projects/providers/claude/models", headers=OWNER_AUTH).json()
        assert {m["id"] for m in codex_rows["models"]} == {"gpt-small", "gpt-large"}
        assert codex_rows["effort_supported"] is False and claude_cat["effort_supported"] is True
        ids = {m["id"]: m for m in claude_cat["models"]}
        assert set(ids) == {"default", "haiku", "opus"} and claude_cat["source"] == "discovered"
        assert ids["haiku"]["family"] == "Haiku" and ids["haiku"]["efforts"] == ["low", "medium"]
        assert all(m["provider"] == "claude" and m["source"] == "discovered" for m in claude_cat["models"])
        tagged = client.post("/projects/providers/claude/tags", headers=OWNER_AUTH,
                             json={"model": "haiku", "tier": "economical"}).json()
        assert next(m for m in tagged["models"] if m["id"] == "haiku")["tier"] == "economical"

        # Role down: the last discovered list is served as stale; with no history, the documented aliases.
        claude.offline = True
        stale = client.get("/projects/providers/claude/models?refresh=true", headers=OWNER_AUTH).json()
        assert stale["stale"] is True and stale["error"] and {m["id"] for m in stale["models"]} == {"default", "haiku", "opus"}
        pilot.catalogs.clear()
        with connect(pilot.path) as db:
            db.execute("DELETE FROM autopilot_settings WHERE key='catalog:claude'")
        aliases = client.get("/projects/providers/claude/models", headers=OWNER_AUTH).json()
        assert aliases["source"] == "documented_alias" and all(m["efforts"] == [] for m in aliases["models"])


def test_configuration_lifecycle_validates_provider_model_pairs(tmp_path):
    client, *_ = relay(tmp_path)
    with client:
        client.get("/projects/providers/claude/models", headers=OWNER_AUTH)
        client.get("/projects/providers/codex/models", headers=OWNER_AUTH)

        def save(agents, **extra):
            return client.post("/projects/settings", headers=OWNER_AUTH, json={"agents": agents} | extra)

        # 1-3 Codex with a Codex model; 4-6 switch to Claude: the stale Codex model is refused, a Claude one saves.
        assert save({"worker": {"provider": "codex", "model": "gpt-small"}}).status_code == 200
        refused = save({"worker": {"provider": "claude", "model": "gpt-small"}})
        assert refused.status_code == 422 and "gpt-small is a Codex model" in refused.json()["detail"]
        assert save({"worker": {"provider": "claude", "model": "opus", "effort": "max"}}).status_code == 200
        assert save({"worker": {"provider": "claude", "model": "haiku", "effort": "max"}}).status_code == 422  # haiku lists low/medium
        # 7 persistence
        settings = client.get("/projects/settings", headers=OWNER_AUTH).json()
        assert settings["settings"]["agents"]["worker"] == {"provider": "claude", "model": "opus", "effort": "max"}
        assert settings["issues"] == []
        # 8 back to Codex: a Claude alias is refused for Codex; a manual unknown Codex ID is allowed.
        assert save({"worker": {"provider": "codex", "model": "opus"}}).status_code == 422
        assert save({"worker": {"provider": "codex", "model": "gpt-experimental-1"}}).status_code == 200
        # fallback and escalation models are checked against their own providers
        assert save({"worker": {"provider": "claude", "fallback": {"provider": "codex", "model": "sonnet"}}}).status_code == 422
        assert client.post("/projects/settings", headers=OWNER_AUTH, json={
            "escalation": {"after": 2, "provider": "claude", "model": "gpt-large"}}).status_code == 422
        # teams
        team = {"id": "mixed", "name": "Mixed", "agents": {"reviewer": {"provider": "claude", "model": "gpt-large"}}}
        assert client.put("/projects/teams", headers=OWNER_AUTH, json={"teams": [team]}).status_code == 422
        team["agents"]["reviewer"]["model"] = "haiku"
        assert client.put("/projects/teams", headers=OWNER_AUTH, json={"teams": [team]}).status_code == 200
        assert client.get("/projects/teams", headers=OWNER_AUTH).json()["issues"]["mixed"] == []


def test_dispatch_uses_the_saved_seat_and_refuses_stale_or_unavailable_models(tmp_path):
    client, pilot, codex, claude = relay(tmp_path)
    with client:
        client.get("/projects/providers/claude/models", headers=OWNER_AUTH)
        # 9 the backend dispatches exactly the saved provider, model and effort
        pid, project = start(client, {"agents": {"worker": {"provider": "claude", "model": "haiku", "effort": "low"},
                                                 "troubleshooter": {"provider": "claude", "model": "opus", "effort": "high"}}})
        wait_for(lambda: project()["status"] == "done")
        dev = next(c for c in claude.calls if "developer agent" in c["prompt"] and "CI build failed" not in c["prompt"])
        fix = next(c for c in claude.calls if "CI build failed" in c["prompt"])
        assert (dev["model"], dev["effort"]) == ("haiku", "low") and (fix["model"], fix["effort"]) == ("opus", "high")
        assert project()["effective"]["agents"]["worker"]["effort_status"] == "applied"
        verified = {m["id"]: m for m in client.get("/projects/providers/claude/models", headers=OWNER_AUTH).json()["models"]}
        assert verified["haiku"]["verified"]["confirmed"] == "claude-haiku-9"

        # A stored configuration from before validation (Codex model on a Claude seat) is never dispatched.
        stale = json.loads(json.dumps(pilot.load(pid)))
        stale.update(status="running", config={"agents": {"worker": {"provider": "claude", "model": "gpt-large"}}})
        stale["tasks"][1]["status"] = "todo"
        before = len(claude.calls)
        pilot.save(stale)
        pilot.wake.set()
        wait_for(lambda: project()["status"] == "blocked")
        assert "gpt-large is a Codex model" in project()["reason"] and len(claude.calls) == before
        assert project()["effective"]["issues"][0]["field"] == "model"
        # The owner corrects it; a Claude-side rejection of the model blocks without substituting another.
        claude.unknown = {"opus"}
        assert client.post(f"/projects/{pid}/policy", headers=OWNER_AUTH, json={
            "agents": {"worker": {"provider": "claude", "model": "opus"}}}).status_code == 202
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "resume"})
        wait_for(lambda: "rejected the model opus" in project()["reason"])
        assert [c["model"] for c in claude.calls[before:]] == ["opus"]
        assert not any("developer agent" in p and "Split" in p for _, _, p in codex.prompts)


def test_codex_effort_is_recorded_as_unsupported():
    from autopilot import Autopilot as A
    pilot = A.__new__(A)
    pilot.catalogs = {}
    pilot.stored = lambda key, default=None: default
    assert pilot.effort_problem("codex", "gpt-small", "high", "the worker") is None  # stored, marked unsupported, not refused
    assert pilot.effort_problem("claude", None, "extreme", "the worker")
