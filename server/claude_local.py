"""Claude Code headless turns for Projects: the official `claude -p` on the Pi, under the role's
claude.ai sign-in, with every built-in tool and MCP server disabled.

The relay sends source text in and validates the JSON reply itself, exactly as for Codex relay
delivery, so a Claude turn never touches GitHub or the filesystem. Field names follow the
Claude Agent SDK message types (`system/init`, `rate_limit_event`, `result`)."""

import json
import re

from codex_cli import CLIError, DirectProblem

EFFORTS = ("low", "medium", "high", "xhigh", "max")
SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\[\]-]{0,127}")
# Credential sources that would bill an API key instead of the signed-in subscription.
BILLED_SOURCES = {"ANTHROPIC_API_KEY", "apiKeyHelper", "/login managed key", "user", "project", "org", "temporary"}
QUOTA_REASONS = {"blocking_limit", "five_hour_line_reached", "budget_exhausted", "rapid_refill_breaker"}
MODEL_TEXT = re.compile(r"model[^.\n]{0,80}(?:not found|not available|does not exist|invalid|not supported|unknown)|"
                        r"(?:invalid|unknown|unsupported) model|issue with the selected model", re.I)
LIMIT_TEXT = re.compile(r"usage limit|rate limit|limit reached|limit will reset|out of extra usage", re.I)


def arguments(session, model, effort):
    args = ["-p", "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands"]
    if model:
        if not MODEL.fullmatch(model):
            raise DirectProblem("model")
        args += ["--model", model]
    if effort:
        if effort not in EFFORTS:
            raise DirectProblem("effort")
        args += ["--effort", effort]
    if session:
        if not SESSION.fullmatch(session):
            raise DirectProblem("session")
        args += ["--resume", session]
    return args


def number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class Turn:
    """Collects one stream-json run and refuses anything outside the tool-free subscription lane."""

    def __init__(self):
        self.init, self.result, self.limits, self.fallbacks = None, None, {}, []

    def __call__(self, event):
        kind, subtype = event.get("type"), event.get("subtype")
        if kind == "system" and subtype == "init":
            if event.get("tools") or event.get("mcp_servers"):
                raise DirectProblem("tools")  # emitted before any model request: nothing ran
            if event.get("apiKeySource") in BILLED_SOURCES:
                raise DirectProblem("sign_in")
            self.init = event
        elif kind == "system" and subtype == "model_refusal_fallback":
            self.fallbacks.append({"from": str(event.get("original_model"))[:128], "to": str(event.get("fallback_model"))[:128]})
        elif kind == "rate_limit_event" and isinstance(event.get("rate_limit_info"), dict):
            info = event["rate_limit_info"]
            name = info.get("rateLimitType") if isinstance(info.get("rateLimitType"), str) else "current"
            utilization = info.get("utilization")
            self.limits[name[:40]] = {
                "window": name[:40], "status": info.get("status") if info.get("status") in {"allowed", "allowed_warning", "rejected"} else None,
                "used_percent": round(utilization * 100) if isinstance(utilization, (int, float)) and 0 <= utilization <= 10 else None,
                "resets_at": number(info.get("resetsAt"))}
        elif kind == "result":
            self.result = event

    def outcome(self):
        if self.init is None or self.result is None:
            raise DirectProblem("interrupted")
        result = self.result
        session = result.get("session_id") or self.init.get("session_id")
        if not isinstance(session, str) or not SESSION.fullmatch(session):
            raise DirectProblem("interrupted")
        text = result.get("result") if isinstance(result.get("result"), str) else ""
        errors = " ".join(e for e in result.get("errors") or [] if isinstance(e, str))
        if result.get("subtype") != "success" or result.get("is_error") is True:
            rejected = any(w["status"] == "rejected" for w in self.limits.values())
            if (rejected or result.get("terminal_reason") in QUOTA_REASONS or result.get("api_error_status") == 429
                    or LIMIT_TEXT.search(text + " " + errors)):
                raise DirectProblem("quota")
            if result.get("api_error_status") == 404 or MODEL_TEXT.search(text + " " + errors):
                raise DirectProblem("model_unavailable")
            if result.get("api_error_status") in (401, 403):
                raise DirectProblem("sign_in")
            raise DirectProblem("provider_error")
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        models = {}
        for name, row in (result.get("modelUsage") or {}).items():
            if isinstance(name, str) and MODEL.fullmatch(name) and isinstance(row, dict):
                models[name] = number(row.get("outputTokens")) or 0
        confirmed = max(models, key=models.get) if models else None
        reported = {"input_tokens": number(usage.get("input_tokens")),
                    "cached_input_tokens": number(usage.get("cache_read_input_tokens")),
                    "cache_write_input_tokens": number(usage.get("cache_creation_input_tokens")),
                    "output_tokens": number(usage.get("output_tokens")),
                    "reasoning_output_tokens": None}  # included in output_tokens; not reported separately
        return {"session": session, "text": text,
                "usage": reported if reported["input_tokens"] is not None or reported["output_tokens"] is not None else None,
                "usage_kind": "per_turn", "confirmed_model": confirmed, "models": sorted(models),
                "configured_model": str(self.init.get("model"))[:128] if self.init.get("model") else None,
                "version": str(self.init.get("claude_code_version"))[:40] if self.init.get("claude_code_version") else None,
                "rate_limits": list(self.limits.values()), "fallbacks": self.fallbacks,
                "num_turns": number(result.get("num_turns"))}


async def project_turn(cli, session, model, effort, prompt):
    """One tool-free Claude turn. Every failure is definite: no tool ran and nothing was written."""
    turn = Turn()
    try:
        await cli.run(arguments(session, model, effort), prompt=prompt, on_event=turn, allow_failure=True)
    except CLIError as exc:
        if turn.limits and any(w["status"] == "rejected" for w in turn.limits.values()):
            raise DirectProblem("quota") from exc
        raise DirectProblem("interrupted") from exc
    except (OSError, ValueError) as exc:
        raise DirectProblem("interrupted") from exc
    return turn.outcome()


def parse(lines):
    """Test helper: feed recorded stream-json lines through the same checks."""
    turn = Turn()
    for line in lines:
        turn(json.loads(line) if isinstance(line, str) else line)
    return turn.outcome()


EFFORT_SET = set(EFFORTS)
INITIALIZE = json.dumps({"type": "control_request", "request_id": "agentrelay-models",
                         "request": {"subtype": "initialize"}}) + "\n"


def model_rows(response):
    """Reduce the CLI's initialize reply (the Agent SDK's supportedModels) to catalog rows."""
    rows = []
    for entry in (response or {}).get("models") or []:
        value = entry.get("value") if isinstance(entry, dict) else None
        if not isinstance(value, str) or not MODEL.fullmatch(value):
            continue
        resolved = entry.get("resolvedModel") if isinstance(entry.get("resolvedModel"), str) and MODEL.fullmatch(entry["resolvedModel"]) else None
        efforts = [e for e in entry.get("supportedEffortLevels") or [] if e in EFFORT_SET] if entry.get("supportsEffort") is True else []
        rows.append({"id": value, "title": str(entry.get("displayName") or value)[:80],
                     "description": str(entry.get("description"))[:240] if entry.get("description") else None,
                     "resolved": resolved, "efforts": efforts, "default_effort": None,
                     "is_default": value == "default"})
    return rows[:40]


async def discover_models(cli):
    """Ask the CLI for its model list with an initialize control request only: stdin closes before any prompt,
    so no model request is made."""
    reply = {}

    def receive(event):
        if (event.get("type") == "control_response" and isinstance(event.get("response"), dict)
                and event["response"].get("request_id") == "agentrelay-models"):
            reply.update(event["response"])
        elif event.get("type") == "result":
            raise DirectProblem("interrupted")  # a turn must never run here

    try:
        await cli.run(["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                       "--tools", "", "--strict-mcp-config", "--disable-slash-commands"],
                      prompt=INITIALIZE, on_event=receive, allow_failure=True)
    except (CLIError, OSError, ValueError) as exc:
        raise DirectProblem("interrupted") from exc
    if reply.get("subtype") != "success" or not isinstance(reply.get("response"), dict):
        raise DirectProblem("interrupted")
    account = reply["response"].get("account") if isinstance(reply["response"].get("account"), dict) else {}
    return {"models": model_rows(reply["response"]), "next_cursor": None,
            "account": {"subscription": str(account.get("subscriptionType"))[:40] if account.get("subscriptionType") else None,
                        "api_provider": str(account.get("apiProvider"))[:40] if account.get("apiProvider") else None}}
