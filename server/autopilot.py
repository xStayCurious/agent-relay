"""Projects autopilot: idea -> interview -> plan -> approved GitHub repo -> Codex Cloud task loop -> CI builds.

Runs inside the existing relay process and SQLite database. Codex work goes through the existing
isolated Codex role (DirectClient.send); no provider code lives here. Worker results come back as
structured JSON file sets that the relay commits to a branch and pull request, so GitHub holds the
authoritative project state.
"""

import asyncio
import json
import logging
import re
import time
from contextlib import suppress
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request as UrlRequest, build_opener
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from codex_cli import DirectProblem
from dispatch import connect
from dispatch_contract import NotSubmitted, SubmissionUncertain, safe_approved_text

LOG = logging.getLogger("agentrelay.autopilot")

PROMPT_LIMIT = 3900
MAX_ITERATIONS, MAX_HOURS, MAX_TASKS, MAX_CI_ATTEMPTS, MAX_PARTS = 60, 72, 40, 3, 6
POLICIES = {
    "rapid": "Rapid prototype: earliest working product; minimal architecture, docs and tests; smoke-test only.",
    "balanced": "Balanced: practical maintainability, functional tests for core behaviour, reasonable security.",
    "production": "Production-ready: thorough tests, security, reliability, documentation and careful review.",
}
BUILDS = ("android", "python", "node", "generic")
REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")
ACCOUNT = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
SAFE_PATH = re.compile(r"(?!/)(?!.*(?:^|/)\.\.(?:/|$))(?!\.git(?:/|$))[A-Za-z0-9._@+/ -]{1,200}")


# ---- GitHub -------------------------------------------------------------------------------------

class GitHubError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    """Minimal REST client using the owner's fine-grained token (never returned to clients)."""

    def __init__(self, token):
        self.token = token
        self.opener = build_opener(NoRedirect)

    def _call(self, method, path, body=None):
        request = UrlRequest("https://api.github.com" + path, method=method,
                             data=None if body is None else json.dumps(body).encode())
        request.add_header("Authorization", f"Bearer {self.token}")
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        request.add_header("User-Agent", "agentrelay")
        if body is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request, timeout=30) as response:
                data = response.read(4 * 1024 * 1024)
                return json.loads(data) if data else {}
        except HTTPError as exc:
            try:
                message = json.loads(exc.read(64 * 1024)).get("message", "")
            except (ValueError, AttributeError):
                message = ""
            raise GitHubError(exc.code, f"GitHub {exc.code}: {str(message)[:300]}") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise GitHubError(0, f"GitHub unreachable: {type(exc).__name__}") from None

    async def call(self, method, path, body=None):
        return await asyncio.to_thread(self._call, method, path, body)

    async def login(self):
        return (await self.call("GET", "/user"))["login"]

    async def create_repo(self, owner, name, private, description):
        body = {"name": name, "private": private, "description": description[:300], "auto_init": True}
        if owner.lower() == (await self.login()).lower():
            return await self.call("POST", "/user/repos", body)
        return await self.call("POST", f"/orgs/{quote(owner)}/repos", body)

    async def commit_files(self, repo, branch, base, message, files, delete=()):
        """Commit full file contents onto branch (created from base when missing); returns the new sha."""
        try:
            head = (await self.call("GET", f"/repos/{repo}/git/ref/heads/{quote(branch)}"))["object"]["sha"]
            exists = True
        except GitHubError as exc:
            if exc.status != 404:
                raise
            head = (await self.call("GET", f"/repos/{repo}/git/ref/heads/{quote(base)}"))["object"]["sha"]
            exists = False
        tree_sha = (await self.call("GET", f"/repos/{repo}/git/commits/{head}"))["tree"]["sha"]
        entries = [{"path": f["path"], "mode": "100644", "type": "blob", "content": f["content"]} for f in files]
        entries += [{"path": p, "mode": "100644", "type": "blob", "sha": None} for p in delete]
        tree = await self.call("POST", f"/repos/{repo}/git/trees", {"base_tree": tree_sha, "tree": entries})
        commit = await self.call("POST", f"/repos/{repo}/git/commits",
                                 {"message": message[:2000], "tree": tree["sha"], "parents": [head]})
        if exists:
            await self.call("PATCH", f"/repos/{repo}/git/refs/heads/{quote(branch)}", {"sha": commit["sha"]})
        else:
            await self.call("POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
        return commit["sha"]

    async def runs(self, repo, sha):
        return (await self.call("GET", f"/repos/{repo}/actions/runs?head_sha={sha}&per_page=20")).get("workflow_runs", [])

    async def artifacts(self, repo, run_id):
        return (await self.call("GET", f"/repos/{repo}/actions/runs/{run_id}/artifacts")).get("artifacts", [])

    async def failure_notes(self, repo, sha):
        notes = []
        checks = (await self.call("GET", f"/repos/{repo}/commits/{sha}/check-runs?per_page=20")).get("check_runs", [])
        for check in checks:
            if check.get("conclusion") not in {"failure", "timed_out"}:
                continue
            notes.append(f"Check {check.get('name')} failed.")
            for note in await self.call("GET", f"/repos/{repo}/check-runs/{check['id']}/annotations?per_page=20"):
                if note.get("annotation_level") == "failure":
                    notes.append(f"{note.get('path')}:{note.get('start_line')} {str(note.get('message'))[:300]}")
        return "\n".join(notes)[:1500] or "CI failed without annotations; check the workflow log."


# ---- workflow templates -------------------------------------------------------------------------

def workflow(build):
    head = "name: Build\non:\n  push:\n    branches: [main]\n  pull_request:\n  workflow_dispatch:\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
    if build == "android":
        return head + (
            "      - uses: actions/setup-java@v4\n        with:\n          distribution: temurin\n          java-version: '17'\n"
            "      - uses: gradle/actions/setup-gradle@v4\n        with:\n          gradle-version: '8.9'\n"
            "      - run: if [ -x ./gradlew ]; then ./gradlew assembleDebug; else gradle assembleDebug; fi\n"
            "      - uses: actions/upload-artifact@v4\n        with:\n          name: app-debug\n          path: '**/build/outputs/apk/**/*.apk'\n          if-no-files-found: error\n")
    if build == "python":
        return head + (
            "      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.12'\n"
            "      - run: if [ -f requirements.txt ]; then pip install -r requirements.txt; fi; pip install pytest\n"
            "      - run: if ls tests test_*.py */test_*.py >/dev/null 2>&1; then pytest -q; else python -m compileall -q .; fi\n"
            "      - run: mkdir -p dist && git archive --format=zip -o dist/source.zip HEAD\n"
            "      - uses: actions/upload-artifact@v4\n        with:\n          name: package\n          path: dist/\n")
    if build == "node":
        return head + (
            "      - uses: actions/setup-node@v4\n        with:\n          node-version: '22'\n"
            "      - run: if [ -f package-lock.json ]; then npm ci; else npm install; fi\n"
            "      - run: npm run build --if-present && npm test --if-present\n"
            "      - uses: actions/upload-artifact@v4\n        with:\n          name: build\n          path: |\n            dist/\n            build/\n          if-no-files-found: warn\n")
    return head + (
        "      - run: if [ -x ./build.sh ]; then ./build.sh; else echo 'No build.sh'; fi\n"
        "      - uses: actions/upload-artifact@v4\n        with:\n          name: build\n          path: dist/\n          if-no-files-found: warn\n")


AGENT_RULES = """# Agent rules

This repository is developed by AI agents coordinated by AgentRelay.

- Keep each change small and focused on the assigned task.
- The build workflow in `.github/workflows/build.yml` must stay green.
- Never commit credentials, keys or tokens.
"""


# ---- request models -----------------------------------------------------------------------------

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewProject(Strict):
    idea: str = Field(min_length=3, max_length=2000)
    mode: Literal["new", "existing", "feature", "bugfix", "audit", "brainstorm"] = "new"
    policy: Literal["rapid", "balanced", "production"] = "rapid"
    planning: Literal["immediate", "essential", "interview", "approval"] = "essential"
    autonomy: Literal["every_task", "milestones", "autonomous", "notify"] = "milestones"
    max_iterations: int = Field(10, ge=1, le=MAX_ITERATIONS)
    max_hours: float = Field(8, gt=0, le=MAX_HOURS)
    github_owner: str = Field("", max_length=39)
    private: bool = True
    repository: str | None = Field(None, max_length=140)
    model: str | None = Field(None, max_length=128)


class Answers(Strict):
    answers: str = Field(min_length=1, max_length=3000)


class Decision(Strict):
    decision: Literal["approve", "reject"]
    value: str | None = Field(None, max_length=300)


class Control(Strict):
    action: Literal["pause", "resume", "stop"]
    max_iterations: int | None = Field(None, ge=1, le=MAX_ITERATIONS)
    max_hours: float | None = Field(None, gt=0, le=MAX_HOURS)
    autonomy: Literal["every_task", "milestones", "autonomous", "notify"] | None = None


class Feedback(Strict):
    text: str = Field(min_length=1, max_length=2000)


class Environment(Strict):
    reference: str = Field(min_length=1, max_length=300)


def extract_json(text):
    """Parse the JSON object in a provider reply (tolerates code fences and surrounding prose)."""
    if not text:
        raise ValueError("Empty reply")
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find("{"):text.rfind("}") + 1]
    data = json.loads(candidate)
    if not isinstance(data, dict):
        raise ValueError("Reply JSON is not an object")
    return data


def clip(value, limit):
    value = "".join(c for c in str(value or "") if safe_approved_text(c))
    return value if len(value) <= limit else value[:limit - 1] + "…"


def slug(value):
    return re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")[:60] or "project"


# ---- engine -------------------------------------------------------------------------------------

class Autopilot:
    ACTIVE = {"interviewing", "planning", "creating_repo", "running"}

    def __init__(self, path, codex, github=None, *, poll=5.0, clock=time.time, backoff=1.0):
        self.path, self.codex, self.github, self.poll, self.clock = path, codex, github, poll, clock
        self.backoff = backoff
        self.worker = None
        self.wake = asyncio.Event()

    # persistence
    def initialize(self):
        with connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS autopilot_projects(id TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL)")
            db.execute("CREATE TABLE IF NOT EXISTS autopilot_events(project TEXT, at REAL, kind TEXT, text TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS autopilot_events_project ON autopilot_events(project, at)")
            db.execute("CREATE TABLE IF NOT EXISTS autopilot_commands(id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, kind TEXT, body TEXT)")
            # A turn interrupted by a restart never reported back: run that task again.
            for (data,) in db.execute("SELECT data FROM autopilot_projects").fetchall():
                project = json.loads(data)
                changed = False
                for task in project["tasks"]:
                    if task["status"] == "working":
                        task["status"], changed = "todo", True
                if changed:
                    db.execute("UPDATE autopilot_projects SET data=? WHERE id=?", (json.dumps(project), project["id"]))

    def load(self, pid):
        with connect(self.path) as db:
            row = db.execute("SELECT data FROM autopilot_projects WHERE id=?", (pid,)).fetchone()
        if row is None:
            raise HTTPException(404, "Unknown project")
        return json.loads(row[0])

    def save(self, project):
        project["updated"] = self.clock()
        with connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO autopilot_projects VALUES (?,?,?)",
                       (project["id"], json.dumps(project), project["updated"]))

    def event(self, project, kind, text):
        with connect(self.path) as db:
            db.execute("INSERT INTO autopilot_events VALUES (?,?,?,?)", (project["id"], self.clock(), kind, clip(text, 1500)))

    def all(self):
        with connect(self.path) as db:
            return [json.loads(d) for (d,) in db.execute("SELECT data FROM autopilot_projects ORDER BY updated DESC")]

    # lifecycle
    def start(self):
        self.worker = asyncio.create_task(self.run())

    async def close(self):
        if self.worker is not None:
            self.worker.cancel()
            with suppress(asyncio.CancelledError):
                await self.worker

    async def run(self):
        while True:
            self.apply_commands()
            for summary in self.all():
                self.apply_commands()  # owner actions take effect between steps, never mid-step
                project = self.load(summary["id"])
                if project["status"] in self.ACTIVE and project.get("retry_at", 0) <= self.clock():
                    try:
                        await self.step(project)
                        if project.get("failures"):
                            project["failures"] = 0
                            self.save(project)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:  # keep the loop alive; record, back off, and stop repeating failures
                        LOG.warning("Autopilot step failed project=%s error=%s", project["id"], type(exc).__name__)
                        project["failures"] = project.get("failures", 0) + 1
                        if project["failures"] >= 5:
                            project["failures"] = 0
                            self.pause(project, f"Stopped after repeated errors: {clip(exc, 300)}. Resume to try again.", "blocked")
                        else:
                            self.retry(project, f"Step failed: {exc}", 60 * project["failures"])
            self.wake.clear()
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.wake.wait(), self.poll)

    def retry(self, project, message, delay):
        project["retry_at"] = self.clock() + delay * self.backoff
        project["error"] = clip(message, 500)
        self.save(project)
        self.event(project, "error", message)

    def pause(self, project, reason, status="paused"):
        project["status"], project["reason"] = status, reason
        self.save(project)
        self.event(project, status, reason)

    # provider access
    async def ask(self, project, prompt, session=None, environment=None, model=None):
        """One Codex Cloud turn through the isolated role; returns (text, session)."""
        if self.codex is None:
            raise NotSubmitted("Codex role is not enabled")
        seen = {}

        def remember(reference):
            seen["session"] = reference
        outcome = await self.codex.send(environment, session, model, clip(prompt, PROMPT_LIMIT), remember)
        return outcome.get("text") or "", outcome.get("session") or seen.get("session") or session

    async def turn(self, project, prompt, *, session=None, environment=None, model=None):
        try:
            return await self.ask(project, prompt, session, environment, model)
        except NotSubmitted:
            self.retry(project, "Codex role busy or unavailable; retrying shortly.", 30)
        except SubmissionUncertain:
            self.retry(project, "Codex delivery could not be confirmed; retrying.", 60)
        except DirectProblem as exc:
            if exc.reason in {"sign_in", "access", "policy", "limits"}:
                self.pause(project, f"Codex needs attention ({exc.reason}). Fix it on the Pi, then resume.")
            else:
                self.retry(project, f"Codex reported {exc.reason}; retrying.", 120)
        return None

    # main state machine
    async def step(self, project):
        handler = getattr(self, "step_" + project["status"])
        await handler(project)

    def context(self, project):
        plan = project.get("plan") or {}
        done = [f"{t['id']} {t['title']} [{t['status']}]" for t in project["tasks"]]
        return clip(f"Project idea: {project['idea']}\nMode: {project['mode']}\nPolicy: {POLICIES[project['policy']]}\n"
                    f"Plan summary: {plan.get('summary', '-')}\nStack: {plan.get('stack', '-')}\n"
                    f"Tasks: {'; '.join(done) or '-'}", 1600)

    async def step_interviewing(self, project):
        count = {"immediate": 0, "essential": 3, "interview": 6, "approval": 3}[project["planning"]]
        if count == 0:
            project["status"] = "planning"
            self.save(project)
            return
        prompt = (f"You are the AgentRelay project manager for a new software project.\n{self.context(project)}\n\n"
                  f"Ask at most {count} short clarifying questions that materially change the plan "
                  "(platform, core features, constraints). Ask none if the idea is already clear.\n"
                  'Reply ONLY with JSON: {"questions": ["..."]}')
        result = await self.turn(project, prompt, model=project.get("model"))
        if result is None:
            return
        text, session = result
        project["manager_session"] = session
        try:
            questions = [clip(q, 300) for q in extract_json(text).get("questions", [])][:count]
        except (ValueError, TypeError):
            questions = [clip(text, 600)] if text.strip() else []
        project["questions"] = questions
        if questions:
            project["status"], project["error"] = "answering", ""
            self.event(project, "questions", "\n".join(questions))
        else:
            project["status"] = "planning"
        self.save(project)

    async def step_planning(self, project):
        builds = "|".join(BUILDS)
        prompt = (f"{'Owner answers: ' + project['answers'] if project.get('answers') else 'No clarification needed.'}\n"
                  f"{self.context(project) if not project.get('manager_session') else ''}\n"
                  "Propose the development plan. Reply ONLY with JSON:\n"
                  '{"repo_name": "kebab-case", "summary": "...", "platform": "...", "stack": "...", '
                  f'"build": "{builds}", "milestones": ["..."], '
                  '"tasks": [{"title": "...", "objective": "...", "acceptance": "...", "milestone": 1}]}\n'
                  "Use 3-8 small ordered tasks, each one change of at most ~10 KB of files. "
                  + ("Task 1 scaffolds a minimal runnable project that builds in GitHub Actions without a Gradle wrapper "
                     "jar (Android) or other binaries. " if not project.get("repository") else
                     f"Work in the existing repository {project['repository']}. ")
                  + "Pick build=android for Android apps, python, node, or generic.")
        result = await self.turn(project, prompt, session=project.get("manager_session"), model=None if project.get("manager_session") else project.get("model"))
        if result is None:
            return
        text, session = result
        project["manager_session"] = session
        try:
            plan = extract_json(text)
            tasks = plan.get("tasks") or []
            if not isinstance(tasks, list) or not tasks:
                raise ValueError("No tasks")
        except (ValueError, TypeError):
            self.retry(project, "The manager's plan was not valid JSON; asking again.", 10)
            return
        build = plan.get("build") if plan.get("build") in BUILDS else "generic"
        project["plan"] = {"repo_name": slug(str(plan.get("repo_name") or project["idea"])), "summary": clip(plan.get("summary"), 800),
                           "platform": clip(plan.get("platform"), 120), "stack": clip(plan.get("stack"), 300), "build": build,
                           "milestones": [clip(m, 200) for m in plan.get("milestones", [])][:10]}
        project["tasks"] = []
        for item in tasks[:12]:
            self.add_task(project, item.get("title"), item.get("objective"), item.get("acceptance"), item.get("milestone"))
        if project.get("repository"):
            project["status"] = "needs_environment" if not project.get("environment") else "running"
            if not project.get("environment"):
                self.approval(project, "environment", f"Paste the Codex Cloud environment link or ID for {project['repository']}.")
        else:
            name = project["plan"]["repo_name"]
            self.approval(project, "create_repo", f"Create {'private' if project['private'] else 'public'} repository "
                                                  f"{project['github_owner'] or '(token account)'}/{name}", value=name)
            project["status"] = "awaiting_approval"
        project["error"] = ""
        self.save(project)
        self.event(project, "plan", f"{project['plan']['summary']}\nTasks: " + "; ".join(t["title"] for t in project["tasks"]))

    def add_task(self, project, title, objective, acceptance, milestone=None, front=False):
        if len(project["tasks"]) >= MAX_TASKS:
            return None
        task = {"id": f"t{project.get('next_task', 1)}", "title": clip(title or "Task", 120), "objective": clip(objective, 1200),
                "acceptance": clip(acceptance, 600), "milestone": milestone if isinstance(milestone, int) else 1,
                "status": "todo", "attempts": 0, "ci_attempts": 0, "session": None, "branch": None, "pr": None,
                "sha": None, "issue": None, "summary": "", "started": None}
        project["next_task"] = project.get("next_task", 1) + 1
        if front:
            index = next((i for i, t in enumerate(project["tasks"]) if t["status"] == "todo"), len(project["tasks"]))
            project["tasks"].insert(index, task)
        else:
            project["tasks"].append(task)
        return task

    def approval(self, project, kind, text, task=None, value=None):
        item = {"id": uuid4().hex[:12], "kind": kind, "text": clip(text, 500), "task": task, "value": value,
                "status": "pending", "at": self.clock()}
        project.setdefault("approvals", []).append(item)
        self.event(project, "approval", text)
        return item

    def pending(self, project, kind, task=None):
        return next((a for a in project.get("approvals", []) if a["status"] == "pending" and a["kind"] == kind
                     and a.get("task") == task), None)

    async def step_creating_repo(self, project):
        if self.github is None:
            self.pause(project, "No GitHub token is configured on the relay. Add one, restart, then resume.", "blocked")
            return
        owner = project["github_owner"] or await self.github.login()
        name = project["plan"]["repo_name"]
        repo = f"{owner}/{name}"
        try:
            await self.github.create_repo(owner, name, project["private"], project["plan"]["summary"] or project["idea"])
        except GitHubError as exc:
            if exc.status != 422:  # 422: already exists (e.g. a retried step); reuse it below
                raise
            self.event(project, "repo", f"{repo} already exists; using it.")
        project["repository"] = repo
        self.save(project)
        readme = f"# {name}\n\n{project['plan']['summary'] or project['idea']}\n\nPlatform: {project['plan']['platform']}\n\nStack: {project['plan']['stack']}\n\nBuilt by AgentRelay.\n"
        files = [{"path": "README.md", "content": readme}, {"path": "AGENTS.md", "content": AGENT_RULES},
                 {"path": ".github/workflows/build.yml", "content": workflow(project["plan"]["build"])}]
        for attempt in range(5):  # the auto-init commit can take a moment to appear
            try:
                await self.github.commit_files(repo, "main", "main", "Initialize project with AgentRelay", files)
                break
            except GitHubError as exc:
                if exc.status not in (404, 409) or attempt == 4:
                    raise
                await asyncio.sleep(3)
        for task in project["tasks"]:
            if task["issue"] is None:
                with suppress(GitHubError):
                    issue = await self.github.call("POST", f"/repos/{repo}/issues", {
                        "title": task["title"], "body": f"{task['objective']}\n\nAcceptance: {task['acceptance']}\n\n_Tracked by AgentRelay ({task['id']})._"})
                    task["issue"] = issue.get("number")
        project["status"] = "needs_environment"
        self.approval(project, "environment", f"Create a Codex Cloud environment for {repo} at chatgpt.com/codex/settings/environments, then paste its link or ID.")
        self.save(project)
        self.event(project, "repo", f"Created https://github.com/{repo}")

    def limit_reason(self, project):
        if project["iterations"] >= project["max_iterations"]:
            return f"Iteration limit reached ({project['iterations']}). Raise it to continue."
        if self.clock() - project["started_at"] > project["max_hours"] * 3600:
            return f"Time limit reached ({project['max_hours']} h). Raise it to continue."
        return None

    async def step_running(self, project):
        active = next((t for t in project["tasks"] if t["status"] in {"ci", "merging", "fixing"}), None)
        if active is not None:
            if active["status"] == "fixing":
                await self.fix(project, active)
            else:
                await self.follow_ci(project, active)
            return
        if any(t["status"] == "review" for t in project["tasks"]):
            return  # waiting for an owner merge decision
        task = next((t for t in project["tasks"] if t["status"] == "todo"), None)
        if task is None:
            self.pause(project, "Backlog complete.", "done")
            return
        reason = self.limit_reason(project)
        if reason:
            self.pause(project, reason)
            return
        previous = next((t for t in reversed(project["tasks"]) if t["status"] == "done"), None)
        if project["autonomy"] == "every_task" or (
                project["autonomy"] == "milestones" and previous and task["milestone"] != previous["milestone"]):
            gate = self.pending(project, "start_task", task["id"])
            approved = any(a["kind"] == "start_task" and a.get("task") == task["id"] and a["status"] == "approved"
                           for a in project.get("approvals", []))
            if not approved:
                if gate is None:
                    self.approval(project, "start_task", f"Start {task['id']}: {task['title']}", task=task["id"])
                project["status"] = "awaiting_approval"
                self.save(project)
                return
        await self.work(project, task)

    async def work(self, project, task):
        task["status"], task["started"] = "working", self.clock()
        task["attempts"] += 1
        project["iterations"] += 1
        self.save(project)
        self.event(project, "task", f"{task['id']} started: {task['title']}")
        prompt = (f"You are a developer agent on GitHub repository {project['repository']} (branch main is checked out).\n"
                  f"Project: {project['plan'].get('summary', project['idea'])}\nStack: {project['plan'].get('stack')}\n"
                  f"Policy: {POLICIES[project['policy']]}\n\nTask {task['id']}: {task['title']}\n{task['objective']}\n"
                  f"Acceptance: {task['acceptance']}\n\n"
                  "Make the change in the checkout and check it builds if you can. Do not push. Keep "
                  ".github/workflows/build.yml working. When finished, reply ONLY with JSON:\n"
                  '{"summary": "...", "files": [{"path": "relative/path", "content": "complete file content"}], '
                  '"delete": ["relative/path"], "more": false}\n'
                  "Include the complete content of every created or changed file. If the reply would exceed 12000 "
                  'characters, send part of the files with "more": true and I will ask for the rest.')
        files, summary = await self.collect(project, task, prompt)
        if files is None:
            return
        await self.publish(project, task, files, summary)

    async def collect(self, project, task, prompt):
        files, deletes, summary = {}, set(), ""
        session = None
        for part in range(MAX_PARTS):
            result = await self.turn(project, prompt if part == 0 else
                                     'Send the next part of the files in the same JSON format, with "more": false when done.',
                                     session=session, environment=project["environment"],
                                     model=project.get("model") if part == 0 and session is None else None)
            if result is None:
                task["status"] = "todo"
                project["iterations"] -= 1 if part == 0 else 0
                self.save(project)
                return None, ""
            text, session = result
            task["session"] = session
            try:
                data = extract_json(text)
            except (ValueError, TypeError):
                if part == 0 and not files:
                    task["status"] = "todo" if task["attempts"] < 3 else "failed"
                    self.save(project)
                    self.event(project, "task", f"{task['id']}: the worker did not return a file result.\n{clip(text, 600)}")
                    if task["status"] == "failed":
                        self.pause(project, f"{task['id']} failed three times without a usable result.")
                    return None, ""
                break
            summary = clip(data.get("summary") or summary, 1000)
            for f in data.get("files") or []:
                path = str(f.get("path", "")).strip().lstrip("./") if isinstance(f, dict) else ""
                if SAFE_PATH.fullmatch(path) and isinstance(f.get("content"), str):
                    files[path] = f["content"]
            deletes.update(p for p in data.get("delete") or [] if isinstance(p, str) and SAFE_PATH.fullmatch(p))
            if not data.get("more"):
                break
        if not files and not deletes:
            task["status"] = "done"
            task["summary"] = summary or "No file changes were needed."
            self.save(project)
            self.event(project, "task", f"{task['id']} finished without changes: {task['summary']}")
            return None, ""
        return {"files": files, "delete": sorted(deletes - files.keys())}, summary

    async def publish(self, project, task, files, summary):
        repo = project["repository"]
        branch = task["branch"] or f"agent/{task['id']}-{slug(task['title'])[:30]}"
        task["branch"], task["summary"] = branch, summary
        sha = await self.github.commit_files(repo, branch, "main", f"{task['title']}\n\n{summary}\n\nAgentRelay task {task['id']}",
                                             [{"path": p, "content": c} for p, c in files["files"].items()], files["delete"])
        task["sha"] = sha
        if task["pr"] is None:
            closes = f"\n\nCloses #{task['issue']}" if task["issue"] else ""
            pr = await self.github.call("POST", f"/repos/{repo}/pulls", {
                "title": task["title"], "head": branch, "base": "main",
                "body": f"{summary}\n\nAgentRelay task {task['id']}, Codex Cloud thread {task['session']}.{closes}"})
            task["pr"] = pr["number"]
        task["status"], task["ci_since"] = "ci", self.clock()
        self.save(project)
        self.event(project, "pr", f"{task['id']}: PR #{task['pr']} ({len(files['files'])} files) https://github.com/{repo}/pull/{task['pr']}")

    async def follow_ci(self, project, task):
        repo = project["repository"]
        if task["status"] == "merging":
            await self.merge(project, task)
            return
        runs = [r for r in await self.github.runs(repo, task["sha"]) if r.get("event") in {"pull_request", "push"}]
        if not runs:
            if self.clock() - task["ci_since"] > 600:
                self.event(project, "ci", f"{task['id']}: no CI run appeared in 10 minutes; continuing without a verified build.")
                await self.passed(project, task, None)
            return
        if any(r.get("status") != "completed" for r in runs):
            return
        failed = [r for r in runs if r.get("conclusion") not in {"success", "skipped", "neutral"}]
        if not failed:
            await self.passed(project, task, runs[0])
            return
        task["ci_attempts"] += 1
        notes = await self.github.failure_notes(repo, task["sha"])
        self.event(project, "ci", f"{task['id']}: CI failed (attempt {task['ci_attempts']}).\n{notes}")
        if task["ci_attempts"] >= MAX_CI_ATTEMPTS:
            task["status"] = "failed"
            self.pause(project, f"{task['id']} still fails CI after {task['ci_attempts']} attempts. Review PR #{task['pr']} or give feedback.")
            return
        task["status"], task["ci_notes"] = "fixing", notes
        self.save(project)
        await self.fix(project, task)

    async def fix(self, project, task):
        reason = self.limit_reason(project)
        if reason:
            self.pause(project, reason)
            return
        project["iterations"] += 1
        self.save(project)
        prompt = (f"The CI build failed for your change. Failure details:\n{task.get('ci_notes', '')}\n\n"
                  'Fix it. Reply ONLY with the same JSON format (complete contents of changed files, "more" as needed).')
        files, summary = await self.collect_followup(project, task, prompt)
        if files is None:
            project["iterations"] -= 1  # nothing was delivered; retried on a later step
            self.save(project)
            return
        await self.publish(project, task, files, summary or task["summary"])

    async def collect_followup(self, project, task, prompt):
        result = await self.turn(project, prompt, session=task["session"], environment=project["environment"])
        if result is None:
            return None, ""
        text, _ = result
        try:
            data = extract_json(text)
        except (ValueError, TypeError):
            return None, ""
        files = {str(f.get("path", "")).strip().lstrip("./"): f.get("content") for f in data.get("files") or []
                 if isinstance(f, dict) and isinstance(f.get("content"), str)}
        files = {p: c for p, c in files.items() if SAFE_PATH.fullmatch(p)}
        deletes = [p for p in data.get("delete") or [] if isinstance(p, str) and SAFE_PATH.fullmatch(p)]
        if not files and not deletes:
            return None, ""
        return {"files": files, "delete": deletes}, clip(data.get("summary"), 1000)

    async def passed(self, project, task, run):
        repo = project["repository"]
        if run is not None:
            artifacts = await self.github.artifacts(repo, run["id"])
            build = {"task": task["id"], "title": task["title"], "run": run["id"], "url": run.get("html_url"),
                     "pr": task["pr"], "at": self.clock(),
                     "artifacts": [{"name": a["name"], "size": a.get("size_in_bytes"),
                                    "url": f"https://github.com/{repo}/actions/runs/{run['id']}/artifacts/{a['id']}"}
                                   for a in artifacts if not a.get("expired")]}
            project.setdefault("builds", []).insert(0, build)
            self.event(project, "build", f"{task['id']}: CI passed" + (f", {len(build['artifacts'])} artifact(s)" if build["artifacts"] else ""))
        if project["autonomy"] in {"autonomous", "notify"} or (project["autonomy"] == "milestones"):
            task["status"] = "merging"
            self.save(project)
            await self.merge(project, task)
        else:
            task["status"] = "review"
            self.approval(project, "merge", f"Merge PR #{task['pr']} for {task['id']}: {task['title']}", task=task["id"])
            project["status"] = "awaiting_approval"
            self.save(project)

    async def merge(self, project, task):
        repo = project["repository"]
        try:
            await self.github.call("PUT", f"/repos/{repo}/pulls/{task['pr']}/merge", {"merge_method": "squash"})
        except GitHubError as exc:
            if exc.status != 405:  # 405: already merged or not mergeable
                raise
            pr = await self.github.call("GET", f"/repos/{repo}/pulls/{task['pr']}")
            if not pr.get("merged"):
                task["status"] = "failed"
                self.pause(project, f"PR #{task['pr']} cannot be merged automatically. Resolve it on GitHub, then resume.")
                return
        with suppress(GitHubError):
            await self.github.call("DELETE", f"/repos/{repo}/git/refs/heads/{quote(task['branch'])}")
        task["status"] = "done"
        self.save(project)
        self.event(project, "merge", f"{task['id']}: merged PR #{task['pr']}")
        await self.review_progress(project, task)

    async def review_progress(self, project, task):
        """Tell the manager what happened and let it adjust the backlog."""
        remaining = [f"{t['id']} {t['title']}" for t in project["tasks"] if t["status"] == "todo"]
        prompt = (f"Task {task['id']} ({task['title']}) was merged with CI passing. Worker summary: {task['summary']}\n"
                  f"Remaining backlog: {'; '.join(remaining) or 'empty'}\n"
                  "Decide what comes next. Reply ONLY with JSON: "
                  '{"add_tasks": [{"title": "...", "objective": "...", "acceptance": "..."}], "done": false, "note": "..."}\n'
                  "Add tasks only if needed to satisfy the requirements; set done=true when they are met.")
        result = await self.turn(project, prompt, session=project.get("manager_session"))
        if result is None:
            project["retry_at"] = 0  # progress review is optional; continue with the backlog
            self.save(project)
            return
        text, session = result
        project["manager_session"] = session
        try:
            data = extract_json(text)
        except (ValueError, TypeError):
            return
        for item in (data.get("add_tasks") or [])[:5]:
            if isinstance(item, dict):
                self.add_task(project, item.get("title"), item.get("objective"), item.get("acceptance"), task["milestone"])
        if data.get("note"):
            self.event(project, "manager", clip(data["note"], 800))
        if data.get("done") is True:
            for t in project["tasks"]:
                if t["status"] == "todo":
                    t["status"] = "skipped"
        self.save(project)

    # ---- owner commands (queued by the API, applied between steps) --------------------------

    def check(self, project, kind, body):
        """Reject commands that cannot apply, so the owner gets an immediate error."""
        if kind == "answers" and project["status"] != "answering":
            raise HTTPException(409, "The manager is not waiting for answers")
        if kind == "decision":
            item = next((a for a in project.get("approvals", []) if a["id"] == body["approval"]), None)
            if item is None or item["status"] != "pending":
                raise HTTPException(404, "No pending approval with that ID")
            if item["kind"] == "environment":
                raise HTTPException(409, "Provide the environment link instead")
        if kind == "environment" and not (project.get("repository") or project["status"] == "awaiting_approval"):
            raise HTTPException(409, "Create or choose the repository first")
        if kind == "feedback" and len(project["tasks"]) >= MAX_TASKS:
            raise HTTPException(409, "Backlog is full")

    def apply_commands(self):
        with connect(self.path) as db:
            rows = db.execute("SELECT id,project,kind,body FROM autopilot_commands ORDER BY id").fetchall()
        for cid, pid, kind, body in rows:
            try:
                project = self.load(pid)
                getattr(self, "apply_" + kind)(project, json.loads(body))
                project["retry_at"] = 0
                self.save(project)
            except HTTPException:
                pass  # the project vanished or the command no longer applies
            except Exception as exc:
                LOG.warning("Autopilot command failed kind=%s error=%s", kind, type(exc).__name__)
            with connect(self.path) as db:
                db.execute("DELETE FROM autopilot_commands WHERE id=?", (cid,))

    def apply_answers(self, project, body):
        if project["status"] == "answering":
            project["answers"], project["status"] = clip(body["answers"], 3000), "planning"
            self.event(project, "answers", body["answers"])

    def apply_decision(self, project, body):
        item = next((a for a in project.get("approvals", []) if a["id"] == body["approval"] and a["status"] == "pending"), None)
        if item is None:
            return
        approve = body["decision"] == "approve"
        item["status"], item["decided"] = ("approved" if approve else "rejected"), self.clock()
        task = next((t for t in project["tasks"] if t["id"] == item.get("task")), None)
        if item["kind"] == "create_repo":
            if approve:
                if body.get("value"):
                    project["plan"]["repo_name"] = slug(body["value"])
                project["status"] = "creating_repo"
            else:
                project["status"], project["reason"] = "stopped", "Repository creation was rejected."
        elif item["kind"] == "start_task" and task is not None:
            if not approve:
                task["status"] = "skipped"
            if project["status"] == "awaiting_approval":
                project["status"] = "running"
        elif item["kind"] == "merge" and task is not None:
            task["status"] = "merging" if approve else "failed"
            if project["status"] == "awaiting_approval":
                project["status"] = "running"
        self.event(project, "decision", f"{body['decision']}: {item['text']}")

    def apply_environment(self, project, body):
        project["environment"] = body["environment"]
        for item in project.get("approvals", []):
            if item["kind"] == "environment" and item["status"] == "pending":
                item["status"], item["decided"], item["value"] = "approved", self.clock(), body["environment"]
        if project["status"] in {"needs_environment", "blocked"} and project.get("repository"):
            project["status"] = "running"
        self.event(project, "environment", f"Codex environment set: {body['environment']}")

    def apply_control(self, project, body):
        if body.get("max_iterations"):
            project["max_iterations"] = body["max_iterations"]
        if body.get("max_hours"):
            project["max_hours"], project["started_at"] = body["max_hours"], self.clock()
        if body.get("autonomy"):
            project["autonomy"] = body["autonomy"]
        action = body["action"]
        if action == "pause" and project["status"] not in {"stopped", "done", "paused"}:
            project["resume_to"] = project["status"]
            project["status"], project["reason"] = "paused", "Paused by the owner."
            self.event(project, "paused", "Paused by the owner.")
        elif action == "stop":
            project["status"], project["reason"] = "stopped", "Stopped by the owner."
            self.event(project, "stopped", "Stopped by the owner.")
        elif action == "resume" and project["status"] in {"paused", "blocked", "done", "stopped"}:
            target = project.get("resume_to") or "running"
            if not project.get("plan"):
                target = "interviewing"
            elif not project.get("repository"):
                target = "awaiting_approval" if self.pending(project, "create_repo") else "creating_repo"
            elif not project.get("environment"):
                target = "needs_environment"
            elif target not in {"running", "awaiting_approval", "answering", "planning", "interviewing"}:
                target = "running"
            for t in project["tasks"]:
                if t["status"] == "failed":
                    t["status"], t["ci_attempts"] = ("ci" if t.get("pr") and t.get("sha") else "todo"), 0
                    t["ci_since"] = self.clock()
            project["status"], project["reason"], project["resume_to"], project["error"] = target, "", None, ""
            self.event(project, "resumed", "Resumed by the owner.")

    def apply_feedback(self, project, body):
        task = self.add_task(project, "Owner feedback: " + body["text"].split("\n")[0][:80], body["text"],
                             "The owner's feedback is addressed and the build stays green.", front=True)
        if task is not None and project["status"] == "done":
            project["status"] = "running"
        self.event(project, "feedback", body["text"])

    # ---- API --------------------------------------------------------------------------------------

    def summary(self, project):
        counts = {}
        for t in project["tasks"]:
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        return {k: project.get(k) for k in ("id", "title", "status", "reason", "repository", "policy", "autonomy",
                                             "iterations", "max_iterations", "updated", "error")} | {
            "tasks": counts, "pending_approvals": sum(a["status"] == "pending" for a in project.get("approvals", [])),
            "latest_build": (project.get("builds") or [None])[0]}

    def routes(self, authorize, require_owner, bounded_body):
        router = APIRouter(prefix="/projects", dependencies=[Depends(authorize), Depends(require_owner)])

        async def parse(http, model):
            try:
                return model.model_validate_json(await bounded_body(http))
            except ValidationError as exc:
                raise HTTPException(422, exc.errors()[0].get("msg", "Invalid request")) from None

        def nudge():
            self.wake.set()

        @router.get("")
        def list_projects():
            return {"github": self.github is not None, "codex": self.codex is not None,
                    "projects": [self.summary(p) for p in self.all()]}

        @router.get("/github")
        async def github_status():
            if self.github is None:
                return {"configured": False, "login": None}
            try:
                return {"configured": True, "login": await self.github.login()}
            except GitHubError as exc:
                raise HTTPException(503, str(exc)) from None

        @router.post("", status_code=201)
        async def create(http: Request):
            body = await parse(http, NewProject)
            if not safe_approved_text(body.idea) or (body.github_owner and not ACCOUNT.fullmatch(body.github_owner)):
                raise HTTPException(422, "Invalid idea or GitHub owner")
            repository = None
            if body.repository:
                repository = body.repository.strip().removeprefix("https://github.com/").strip("/")
                owner, _, name = repository.partition("/")
                if not ACCOUNT.fullmatch(owner) or not REPO.fullmatch(name):
                    raise HTTPException(422, "Use owner/repository for an existing repository")
            if len(self.all()) >= 50:
                raise HTTPException(409, "Project limit reached")
            now = self.clock()
            project = body.model_dump() | {
                "id": uuid4().hex[:12], "title": clip(body.idea.split("\n")[0], 60), "status": "interviewing",
                "repository": repository, "environment": None, "manager_session": None, "questions": [], "answers": "",
                "plan": None, "tasks": [], "approvals": [], "builds": [], "iterations": 0, "started_at": now,
                "created": now, "reason": "", "error": ""}
            if body.mode in {"existing", "feature", "bugfix", "audit"} and not repository:
                raise HTTPException(422, "This mode needs an existing owner/repository")
            self.save(project)
            self.event(project, "created", f"Project created: {project['idea']}")
            nudge()
            return self.summary(project)

        @router.get("/{pid}")
        def detail(pid: str):
            project = self.load(pid)
            with connect(self.path) as db:
                events = [{"at": at, "kind": kind, "text": text} for at, kind, text in db.execute(
                    "SELECT at,kind,text FROM autopilot_events WHERE project=? ORDER BY at DESC LIMIT 150", (pid,))]
            return project | {"events": events}

        def queue(pid, kind, body):
            project = self.load(pid)
            self.check(project, kind, body)
            with connect(self.path) as db:
                db.execute("INSERT INTO autopilot_commands(project,kind,body) VALUES (?,?,?)", (pid, kind, json.dumps(body)))
            nudge()
            return self.summary(project) | {"queued": kind}

        @router.post("/{pid}/answers", status_code=202)
        async def answer(pid: str, http: Request):
            body = await parse(http, Answers)
            if not safe_approved_text(body.answers):
                raise HTTPException(422, "Invalid answers")
            return queue(pid, "answers", body.model_dump())

        @router.post("/{pid}/approvals/{aid}", status_code=202)
        async def decide(pid: str, aid: str, http: Request):
            body = await parse(http, Decision)
            return queue(pid, "decision", body.model_dump() | {"approval": aid})

        @router.post("/{pid}/environment", status_code=202)
        async def environment(pid: str, http: Request):
            body = await parse(http, Environment)
            from direct import environment_reference
            try:
                env = environment_reference(body.reference.strip())
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if not env:
                raise HTTPException(422, "Enter a Codex Cloud environment ID or link")
            return queue(pid, "environment", {"environment": env})

        @router.post("/{pid}/control", status_code=202)
        async def control(pid: str, http: Request):
            body = await parse(http, Control)
            return queue(pid, "control", body.model_dump())

        @router.post("/{pid}/feedback", status_code=202)
        async def feedback(pid: str, http: Request):
            body = await parse(http, Feedback)
            if not safe_approved_text(body.text):
                raise HTTPException(422, "Invalid feedback")
            return queue(pid, "feedback", body.model_dump())

        return router


def github_from_token(token):
    return GitHub(token) if token else None
