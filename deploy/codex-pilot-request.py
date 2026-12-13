#!/usr/bin/env python3
"""Run one owner-reviewed AgentRelay pilot request over the Pi's loopback relay."""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID, uuid4

KEY_DIR = Path("/etc/agentrelay")
PROMPT = (
    "Propose exactly one Codex task and no dependencies. In the disposable repository, add "
    "the line 'AgentRelay Codex pilot' to README.md. Scope only README.md. Keep the existing "
    "CI workflow unchanged, open one result PR on the assigned branch, and do not merge it."
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(path, *, body=None, owner=False):
    headers = {"Authorization": "Bearer " + (KEY_DIR / "relay.key").read_text().strip()}
    if owner:
        headers["X-AgentRelay-Owner-Key"] = (KEY_DIR / "owner.key").read_text().strip()
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        headers["Content-Type"] = "application/json"
    action = Request("http://127.0.0.1:8765" + path, data=data, headers=headers)
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(action, timeout=255) as response:
            return json.load(response)
    except HTTPError as exc:
        raise SystemExit(f"Relay rejected {path} (HTTP {exc.code}): "
                         + exc.read(2048).decode("utf-8", errors="replace")) from None
    except URLError:
        raise SystemExit("Could not reach the local relay. Query the same plan ID before retrying.") from None


def checked_plan(plan_id, project=None):
    view = request(f"/plans/{plan_id}")
    if view.get("simulated") is not False:
        raise SystemExit("Use the explicitly approved Codex pilot relay")
    plan = view["plan"]
    if project is not None and plan["project"] != project:
        raise SystemExit("Plan project does not match the disposable repository")
    tasks = plan["tasks"]
    if len(tasks) != 1 or tasks[0]["agent"] != "codex" or tasks[0]["dependencies"] or (
        tasks[0]["allowed_paths"] != ["README.md"]
    ):
        raise SystemExit("Plan is outside the one-task Codex / README.md pilot scope. Leave it unapproved.")
    return view


def propose(project, plan_id):
    request("/plans", body={"id": str(plan_id), "project": project, "prompt": PROMPT}, owner=True)
    view = checked_plan(plan_id, project.lower())
    print(json.dumps(view, indent=2, ensure_ascii=True))
    if view["state"] != "proposed":
        return
    if not sys.stdin.isatty():
        raise SystemExit("Interactive owner review is required")
    if input("Review the full plan. Type its full digest to approve once: ").strip() != view["digest"]:
        raise SystemExit("Plan remains unapproved")
    print(json.dumps(request(f"/plans/{plan_id}/approve/{view['digest']}", body={}, owner=True), indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    submit = commands.add_parser("propose")
    submit.add_argument("project")
    submit.add_argument("plan_id", nargs="?", type=UUID)
    status = commands.add_parser("status")
    status.add_argument("plan_id", type=UUID)
    verify = commands.add_parser("verify")
    verify.add_argument("plan_id", type=UUID)
    verify.add_argument("pr", type=int)
    args = parser.parse_args()

    if args.action == "propose":
        if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", args.project):
            parser.error("Expected owner/repository")
        plan_id = args.plan_id or uuid4()
        print(f"Plan ID: {plan_id}", flush=True)
        propose(args.project, plan_id)
        return

    view = checked_plan(args.plan_id)
    if args.action == "status":
        print(json.dumps(view, indent=2, ensure_ascii=True))
        return
    tasks = view["tasks"]
    if args.pr < 1 or len(tasks) != 1 or tasks[0]["status"] not in {"submitted", "unknown", "completed"}:
        parser.error("A submitted or uncertain pilot execution and a positive PR number are required")
    task = tasks[0]
    endpoint = f"/executions/{UUID(task['id'])}/{UUID(task['attempt_id'])}"
    print(json.dumps(request(f"{endpoint}/verify/{args.pr}", body={}, owner=True), indent=2))


if __name__ == "__main__":
    main()
