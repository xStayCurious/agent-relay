"""Scoped GitHub REST client and immutable specification publisher."""

import asyncio
import base64
import json
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, build_opener

from dispatch_contract import NotSubmitted, is_sha, spec_document, specification_path, validate_spec
from github_evidence import NoRedirect
from projects import canonical_project


class ScopedGitHub:
    """Accept a short-lived installation credential from a trusted caller."""

    def __init__(self, dispatch_id, repositories, dispatch_token, target_read_token, *, enabled=False):
        self.dispatch_id = dispatch_id
        self.repositories = {key: canonical_project(value) for key, value in repositories.items()}
        if enabled and (not dispatch_token or not target_read_token or dispatch_token == target_read_token):
            raise ValueError("Separate dispatch-write and target-read credentials are required")
        self.dispatch_token = dispatch_token
        self.target_read_token = target_read_token
        self.enabled = enabled
        self.opener = build_opener(NoRedirect())

    def _request(self, repo, method, path, body, missing):
        from claude_trigger import GitHubRejected, GitHubUnavailable

        if not self.enabled or repo not in self.repositories or (method != "GET" and repo != self.dispatch_id):
            raise GitHubRejected(403)
        token = self.dispatch_token if repo == self.dispatch_id else self.target_read_token
        request = Request(
            f"https://api.github.com/repos/{self.repositories[repo]}/{path}",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                     "Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method=method,
        )
        try:
            with self.opener.open(request, timeout=8) as response:
                data = response.read(2 * 1024 * 1024 + 1)
                if len(data) > 2 * 1024 * 1024 or (
                    not path.startswith("compare/") and 'rel="next"' in response.headers.get("Link", "")
                ):
                    raise GitHubUnavailable("GitHub response exceeds safe read limits")
                return json.loads(data)
        except HTTPError as exc:
            if exc.code == 404 and missing and method == "GET":
                return None
            competing = exc.code == 409
            if exc.code == 422:
                try:
                    error = json.loads(exc.read(16 * 1024))
                    details = error["errors"]
                    competing = not details or any(
                        item.get("code") not in {"missing", "missing_field", "invalid"}
                        or "already exist" in item.get("message", "").lower() for item in details
                    )
                except (ValueError, TypeError, KeyError, AttributeError, OSError):
                    competing = True
            raise GitHubRejected(exc.code, already_exists=competing) from None
        except (OSError, ValueError):
            raise GitHubUnavailable("GitHub transport or response failure") from None

    async def request(self, repo, method, path, *, body=None, missing=False):
        return await asyncio.to_thread(self._request, repo, method, path, body, missing)

    async def get_ref(self, repo_id, ref):
        value = await self.request(repo_id, "GET", f"git/ref/{quote(ref, safe='/')}", missing=True)
        return value["object"]["sha"] if value else None

    async def list_refs(self, repo_id, prefix):
        data = await self.request(repo_id, "GET", f"git/matching-refs/{quote(prefix, safe='/')}")
        return tuple(item["ref"].removeprefix("refs/") for item in data)

    async def is_ancestor(self, repo_id, ancestor, descendant):
        if not is_sha(ancestor) or not is_sha(descendant):
            return False
        if ancestor == descendant:
            return True
        data = await self.request(repo_id, "GET", f"compare/{ancestor}...{descendant}?per_page=1")
        return data["status"] == "ahead" and data["merge_base_commit"]["sha"] == ancestor

    async def get_file(self, repo_id, path, ref):
        data = await self.request(repo_id, "GET", f"contents/{quote(path, safe='/')}?{urlencode({'ref': ref})}",
                                  missing=True)
        if data is None:
            return None
        if data["type"] != "file" or data["encoding"] != "base64":
            raise ValueError("Expected GitHub file bytes")
        return base64.b64decode("".join(data["content"].splitlines()), validate=True)

    async def list_pulls_by_head(self, repo_id, head_ref):
        owner = self.repositories[repo_id].split("/")[0]
        query = urlencode({"state": "all", "head": f"{owner}:{head_ref}", "per_page": 50})
        pulls = await self.request(repo_id, "GET", f"pulls?{query}")
        return tuple(item["number"] for item in pulls)

    async def get_pull(self, repo_id, number):
        from claude_trigger import GitHubUnavailable, PullSnapshot
        from datetime import datetime

        prefix = f"pulls/{int(number)}"
        data = await self.request(repo_id, "GET", prefix, missing=True)
        if data is None:
            return None
        files = await self.request(repo_id, "GET", f"{prefix}/files?per_page=100")
        commits = await self.request(repo_id, "GET", f"{prefix}/commits?per_page=100")
        head = data["head"]
        pointers = [file["filename"] for file in files if file["filename"].startswith("agentrelay/dispatch/")]
        pointer = await self.get_file(repo_id, pointers[0], head["sha"]) if len(pointers) == 1 else None
        final = await self.request(repo_id, "GET", prefix)
        def identity(pr):
            return (
                pr["number"], pr["state"], pr["draft"], pr["merged"], pr["user"]["id"],
                tuple(((pr[key]["repo"] or {}).get("id"), pr[key]["ref"], pr[key]["sha"])
                      for key in ("base", "head")),
                pr["body"], pr["changed_files"], pr["commits"],
            )

        if (identity(final) != identity(data) or len(files) != data["changed_files"]
                or len(commits) != data["commits"] or not commits or commits[-1]["sha"] != head["sha"]):
            raise GitHubUnavailable("Could not obtain a stable PR snapshot")
        return PullSnapshot(number, data["state"], data["draft"], data["merged"], data["user"]["id"],
                            data["base"]["repo"]["id"], data["base"]["ref"],
                            (head["repo"] or {}).get("id"), head["ref"], head["sha"], data["body"] or "",
                            tuple((file["filename"], file["status"]) for file in files),
                            tuple((commit["sha"], (commit["author"] or {}).get("id"),
                                   (commit["committer"] or {}).get("id")) for commit in commits),
                            pointer, datetime.fromisoformat(data["created_at"]).timestamp())

    async def create_ref(self, repo_id, ref, sha):
        await self.request(repo_id, "POST", "git/refs", body={"ref": f"refs/{ref}", "sha": sha})

    async def put_file(self, repo_id, branch, path, content, message):
        result = await self.request(repo_id, "PUT", f"contents/{quote(path, safe='/')}", body={
            "branch": branch, "content": base64.b64encode(content).decode("ascii"), "message": message,
        })
        return result["commit"]["sha"]

    async def create_pull(self, repo_id, *, title, body, head, base):
        result = await self.request(repo_id, "POST", "pulls",
                                    body={"title": title, "body": body, "head": head, "base": base})
        return result["number"]


class SpecPublisher:
    def __init__(self, github, dispatch_id, protected_branch):
        self.github = github
        self.dispatch_id = dispatch_id
        self.protected_branch = protected_branch

    async def publish(self, spec):
        validate_spec(spec)
        if spec.agent != "claude" or spec.repository_id == self.dispatch_id:
            raise NotSubmitted("Invalid dispatch target")
        github, repository = self.github, self.dispatch_id
        path, document = specification_path(spec), spec_document(spec)
        tip = await github.get_ref(repository, f"heads/{self.protected_branch}")
        if not is_sha(tip):
            raise NotSubmitted("Protected specification branch unavailable")
        existing = await github.get_file(repository, path, tip)
        if existing is not None:
            if existing != document:
                raise NotSubmitted("Immutable specification bytes disagree")
            return tip
        commit = await github.put_file(repository, self.protected_branch, path, document,
                                       f"Publish approved task {spec.task_id}")
        current_tip = await github.get_ref(repository, f"heads/{self.protected_branch}")
        if (not is_sha(commit) or not is_sha(current_tip)
                or not await github.is_ancestor(repository, commit, current_tip)
                or await github.get_file(repository, path, commit) != document):
            raise NotSubmitted("Specification publication could not be verified")
        return commit
