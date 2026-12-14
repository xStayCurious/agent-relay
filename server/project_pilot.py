"""One serial, owner-approved Codex backlog per private GitHub project."""
import asyncio
import base64
import json
import time
from urllib.error import HTTPError
from urllib.request import Request as GitHubRequest, build_opener
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from direct import clean_text, environment_reference, problem_text
from codex_cli import DirectProblem
from dispatch import connect
from dispatch_contract import NotSubmitted, is_sha, safe_approved_text, valid_branch
from github_evidence import GitHubReader, NoRedirect
from projects import canonical_project


class Idea(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    idea: str = Field(min_length=1, max_length=800)
    target: str = Field(min_length=1, max_length=200)
    acceptance: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=100)
    tasks: list[str] = Field(min_length=1, max_length=10)
    iterations: int = Field(ge=1, le=10)
    minutes: int = Field(ge=5, le=240)


class PilotGitHub:
    def __init__(self, owner, template, token):
        self.owner = canonical_project(f"{owner}/example").split("/")[0]
        self.template = canonical_project(template)
        self.token = token

    def create(self, project):
        request = GitHubRequest(
            f"https://api.github.com/repos/{self.template}/generate",
            data=json.dumps({"owner": self.owner, "name": project["name"], "private": True}).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                     "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
        )
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            repo = json.loads(response.read(512 * 1024))
        if (repo["full_name"].lower() != project["repo"] or repo["private"] is not True
                or not valid_branch(repo["default_branch"]) or type(repo["id"]) is not int):
            raise ValueError("Unexpected repository")
        return {"repo_id": repo["id"], "base": repo["default_branch"]}

    def publish_site(self, project, html):
        # Only this constant file and the relay-generated branch are writable.
        repo, branch = project["repo"], project["branch"]
        root = f"repos/{repo}"
        reader = GitHubReader(self.token, [repo])
        identity = reader.get(root)
        if (identity["id"] != project["repo_id"] or identity["private"] is not True
                or identity["full_name"].lower() != repo or identity["default_branch"] == branch
                or branch != "agentrelay-" + UUID(project["id"]).hex):
            raise ValueError("Unexpected repository or branch")

        def write(method, path, fields):
            request = GitHubRequest(
                f"https://api.github.com/{root}/{path}", method=method,
                data=json.dumps(fields).encode(),
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                         "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
            )
            with build_opener(NoRedirect()).open(request, timeout=10) as response:
                return json.loads(response.read(512 * 1024))

        path = "contents/site/index.html"
        fields = {"branch": branch, "message": project["results"][-1]["marker"],
                  "content": base64.b64encode(html.encode()).decode()}
        if len(project["results"]) == 1:
            write("POST", "git/refs", {"ref": f"refs/heads/{branch}", "sha": project["previous"]})
        else:
            fields["sha"] = reader.get(f"{root}/{path}?ref={project['previous']}")["sha"]
        if reader.get(f"{root}/git/ref/heads/{branch}")["object"]["sha"] != project["previous"]:
            raise ValueError("Work branch moved")
        write("PUT", path, fields)

    def inspect(self, project):
        repo = project["repo"]
        reader = GitHubReader(self.token, [repo])
        root = f"repos/{repo}"
        identity = reader.get(root)
        if (identity["id"] != project["repo_id"] or identity["private"] is not True
                or identity["full_name"].lower() != repo or identity["default_branch"] != project["base"]):
            raise ValueError("Repository identity changed")
        if project["state"] == "ready":
            sha = reader.get(f"{root}/commits/{project['base']}")["sha"]
            if not is_sha(sha):
                raise ValueError("Invalid base")
            workflow = reader.get(f"{root}/contents/.github/workflows/agentrelay.yml?ref={sha}")
            if not is_sha(workflow["sha"]):
                raise ValueError("Invalid workflow")
            return {"previous": sha, "workflow": workflow["sha"]}

        branch = project["branch"]
        sha = reader.get(f"{root}/git/ref/heads/{branch}")["object"]["sha"]
        if not is_sha(sha) or sha == project["previous"]:
            return None
        commit = reader.get(f"{root}/commits/{sha}")
        marker = project["results"][-1]["marker"]
        if marker not in commit["commit"]["message"].splitlines():
            return None
        compare = reader.get(f"{root}/compare/{project['previous']}...{sha}?per_page=100")
        if compare["status"] != "ahead" or compare["merge_base_commit"]["sha"] != project["previous"]:
            raise ValueError("Unexpected ancestry")
        workflow = reader.get(f"{root}/contents/.github/workflows/agentrelay.yml?ref={sha}")
        if workflow["sha"] != project["workflow"]:
            raise ValueError("Build definition changed")
        actions = f"{root}/actions"
        runs = reader.get(f"{actions}/workflows/agentrelay.yml/runs?head_sha={sha}&event=push&per_page=100")
        matching = [run for run in runs["workflow_runs"] if run["head_sha"] == sha
                    and run["head_branch"] == branch and run["event"] == "push"
                    and run["head_repository"]["id"] == project["repo_id"]]
        if not matching:
            return None
        run = max(matching, key=lambda r: r["id"])
        if run["status"] != "completed":
            return None
        run_id = int(run["id"])
        url = f"https://github.com/{repo}/actions/runs/{run_id}"
        result = {"run": url, "sha": sha, "conclusion": run["conclusion"]}
        if run["conclusion"] == "success":
            artifacts = reader.get(f"{actions}/runs/{run_id}/artifacts?per_page=100")
            for item in artifacts["artifacts"]:
                if item["name"] == "agentrelay-build" and not item["expired"] and item["size_in_bytes"] > 0:
                    result["artifact"] = f"{url}/artifacts/{int(item['id'])}"
                    break
        if reader.get(f"{root}/git/ref/heads/{branch}")["object"]["sha"] != sha:
            return None
        return result


class ProjectPilot:
    def __init__(self, path, github, codex):
        self.path, self.github, self.codex = path, github, codex

    def initialize(self):
        with connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS pilot_projects(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("""UPDATE pilot_projects SET data=json_set(data,'$.state','unknown',
                       '$.note','Interrupted operation. Check GitHub and Codex before taking further action.')
                       WHERE json_extract(data,'$.state') IN ('creating','sending','publishing')""")

    def load(self, uid):
        with connect(self.path) as db:
            row = db.execute("SELECT data FROM pilot_projects WHERE id=?", (uid,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown project")
        return json.loads(row[0])

    def save(self, project):
        with connect(self.path) as db:
            db.execute("UPDATE pilot_projects SET data=? WHERE id=?", (json.dumps(project), project["id"]))

    def routes(self, authorize, require_owner, bounded_body):
        router = APIRouter(prefix="/projects", dependencies=[Depends(authorize), Depends(require_owner)])

        @router.get("")
        async def projects():
            with connect(self.path) as db:
                rows = db.execute("SELECT data FROM pilot_projects ORDER BY rowid DESC")
                projects = [json.loads(row[0]) for row in rows]
                for project in projects:
                    project.pop("html", None)
                return {"owner": self.github.owner, "template": self.github.template, "projects": projects}

        @router.post("/{identifier}")
        async def propose(identifier: UUID, request: Request):
            uid = str(identifier)
            try:
                idea = Idea.model_validate_json(await bounded_body(request))
                repo = canonical_project(f"{self.github.owner}/{idea.name}")
                fields = [idea.idea, idea.target, idea.acceptance, *idea.tasks]
                if any(not value.strip() or len(value) > 800 or not safe_approved_text(value) for value in fields):
                    raise ValueError()
            except ValueError:
                raise HTTPException(422, "Check repository name, requirements, tasks and limits.") from None
            project = dict(idea.model_dump(), id=uid, repo=repo, template=self.github.template,
                           branch=f"agentrelay-{identifier.hex}", state="draft", paused=False,
                           results=[], note="", thread=None)
            with connect(self.path) as db:
                db.execute("INSERT OR IGNORE INTO pilot_projects VALUES (?,?)", (uid, json.dumps(project)))
            existing = self.load(uid)
            if any(existing[key] != value for key, value in idea.model_dump().items()):
                raise HTTPException(409, "Project identifier already in use")
            return existing

        @router.post("/{identifier}/{action}")
        async def control(identifier: UUID, action: str, request: Request):
            body = await bounded_body(request)
            project = self.load(str(identifier))
            state = project["state"]
            if project["template"] != self.github.template or project["repo"].split("/")[0] != self.github.owner:
                raise HTTPException(409, "Restore the original GitHub configuration")
            if action == "create" and state == "draft":
                project["state"] = "approved"
            elif action == "start" and state == "environment":
                try:
                    settings = json.loads(body)
                    env = environment_reference(settings["environment"])
                    if not env:
                        raise ValueError()
                except (ValueError, KeyError, TypeError, AttributeError):
                    raise HTTPException(422, "Supply the saved Codex environment for this repository.") from None
                project.update(state="ready", environment=env, site=settings.get("site") is True,
                               deadline=time.time() + project["minutes"] * 60)
            elif action in ("pause", "resume", "cancel") and state not in ("complete", "cancelled"):
                if action == "cancel":
                    project["state"] = "cancelled"
                else:
                    project["paused"] = action == "pause"
            else:
                raise HTTPException(409, "Refresh project status before continuing")
            self.save(project)
            return project

        return router

    async def advance(self, project):
        uid = project["id"]
        state = project["state"]
        if project["paused"] or state not in ("approved", "ready", "waiting", "next", "generated"):
            return
        if project["template"] != self.github.template or project["repo"].split("/")[0] != self.github.owner:
            return
        if time.time() >= project.get("deadline", float("inf")):
            project.update(state="stopped", note="Time limit reached")
            self.save(project)
            return
        if state == "approved":
            project["state"] = "creating"
            self.save(project)
            result = await asyncio.to_thread(self.github.create, project)
            project = self.load(uid)
            project.update(result)
            if project["state"] == "creating":
                project["state"] = "environment"
            self.save(project)
            return
        if state == "generated":
            project["state"] = "publishing"
            self.save(project)
            await asyncio.to_thread(self.github.publish_site, project, project["html"])
            project = self.load(uid)
            project.pop("html", None)
            if project["state"] == "publishing":
                project["state"] = "waiting"
            self.save(project)
            return
        if state in ("ready", "waiting"):
            evidence = await asyncio.to_thread(self.github.inspect, project)
            project = self.load(uid)
            if project["state"] != state or not evidence:
                return
            if state == "ready":
                project.update(evidence, state="next", note="")
            else:
                project["note"] = ""
                project["results"][-1].update(evidence)
                count = len(project["results"])
                if not evidence.get("artifact"):
                    project.update(state="blocked", note="Check the build and agentrelay-build artifact on GitHub.")
                elif count == len(project["tasks"]):
                    project["state"] = "complete"
                elif not project["thread"]:
                    project.update(state="blocked", note="Build verified. The original Codex thread is unavailable.")
                elif count >= project["iterations"]:
                    project.update(state="stopped", note="Iteration limit reached")
                else:
                    project.update(state="next", previous=evidence["sha"])
            self.save(project)
            return

        task = project["tasks"][len(project["results"])]
        marker = f"AgentRelay-Task: {uuid4()}"
        instruction = (
            f"Work only in {project['repo']}. Verify the remote matches before writing. "
            f"Use branch {project['branch']} from {project['previous']}. "
            "Stop on mismatch. Implement only the current task, test, commit and push that branch. "
            "Do not change workflows, merge, deploy, release, spend money, delete data or force push. "
            f"Include this exact line in your final commit message:\n{marker}\n"
            "Report what changed and any blockers.\n"
        )
        if project.get("site"):
            instruction = (
                "Return only a complete self-contained HTML document for site/index.html. "
                "Start with <!doctype html> and end with </html>. No fences, explanations or external assets. "
                "Keep the document under 14000 characters. Incorporate earlier work from this conversation. "
                "Do not push, write files, execute commands, or use external services. The relay will commit it.\n"
            )
        prompt = (
            instruction +
            f"Objective: {project['idea']}\nTarget: {project['target']}\n"
            f"Acceptance: {project['acceptance']}\nCurrent task: {task}"
        )
        project.update(state="sending", note="")
        project["results"].append({"task": task, "marker": marker})
        self.save(project)

        def remember(thread):
            current = self.load(uid)
            if current["thread"] and current["thread"] != thread:
                raise ValueError("Unexpected conversation")
            current["thread"] = thread
            self.save(current)

        try:
            response = await self.codex.send(project["environment"], project["thread"], None, prompt, remember)
        except (DirectProblem, NotSubmitted) as exc:
            project = self.load(uid)
            if project["state"] != "sending":
                return
            if isinstance(exc, DirectProblem) and exc.uncertain and project.get("site"):
                project.update(state="unknown", note="Check Codex. The complete HTML result was not received.")
            elif isinstance(exc, DirectProblem) and exc.uncertain:
                project.update(state="waiting", note="Unconfirmed delivery. Checking GitHub for the task commit.")
            else:
                reason = exc.reason if isinstance(exc, DirectProblem) else "role"
                project.update(state="blocked", note=problem_text("codex", reason))
            self.save(project)
            return
        project = self.load(uid)
        reply = (response.get("text") or "").strip()
        if project["state"] == "sending":
            if project.get("site"):
                if (not reply.lower().startswith("<!doctype html>") or not reply.lower().endswith("</html>")
                        or len(reply) >= 16000 or not safe_approved_text(reply)):
                    project.update(state="blocked", note="Codex did not return a complete, bounded HTML file.")
                else:
                    project["results"][-1]["reply"] = "Received site/index.html from Codex Cloud."
                    project.update(state="generated", html=reply)
            else:
                project["results"][-1]["reply"] = clean_text(reply)[:2000]
                project["state"] = "waiting"
        self.save(project)

    async def run(self):
        while True:
            with connect(self.path) as db:
                ids = [row[0] for row in db.execute("SELECT id FROM pilot_projects")]
            for uid in ids:
                try:
                    await self.advance(self.load(uid))
                except Exception as exc:
                    current = self.load(uid)
                    if current["state"] in ("sending", "creating", "publishing"):
                        current.update(state="unknown", note="Check Codex and GitHub. Delivery is uncertain.")
                    elif current["state"] in ("ready", "waiting"):
                        if isinstance(exc, HTTPError) or isinstance(exc.__cause__, HTTPError):
                            current["note"] = "Waiting for GitHub. Check repository access, branch and workflow."
                        else:
                            current["note"] = "Could not verify the build. Check GitHub and the approved branch."
                    self.save(current)
            await asyncio.sleep(10)
