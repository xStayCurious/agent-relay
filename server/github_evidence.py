"""Read-only verification of an approved task's GitHub result."""

import json
import re
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from manager import safe_path, within


class EvidenceError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def is_installation_token(value):
    return isinstance(value, str) and re.fullmatch(r"ghs_[A-Za-z0-9_]{12,512}", value) is not None


class GitHubReader:
    def __init__(self, token, projects):
        self.token = token
        self.projects = frozenset(projects)
        self.opener = build_opener(NoRedirect())

    def get(self, path):
        parsed = urlsplit(path)
        components = unquote(parsed.path).split("/")
        if (parsed.scheme or parsed.netloc or parsed.fragment or len(components) < 3
                or components[0] != "repos" or "/".join(components[1:3]) not in self.projects
                or any(part in {".", ".."} for part in components)
                or any(char in path for char in ("\r", "\n", "\\"))):
            raise EvidenceError("Evidence path is outside the configured repositories")
        request = Request("https://api.github.com/" + path, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        try:
            with self.opener.open(request, timeout=8) as response:
                body = response.read(8 * 1024 * 1024 + 1)
                if len(body) > 8 * 1024 * 1024 or ("/compare/" not in path and
                                                       'rel="next"' in response.headers.get("Link", "")):
                    raise EvidenceError("GitHub response exceeds the verification limit")
            return json.loads(body)
        except (OSError, ValueError) as exc:
            raise EvidenceError("GitHub evidence unavailable") from exc


def result_identity(pr):
    return (
        pr["state"], pr["draft"], pr["user"]["id"], pr["body"], pr["changed_files"],
        tuple(((pr[key]["repo"] or {}).get("id"), pr[key]["ref"], pr[key]["sha"])
              for key in ("base", "head")),
    )


def verify(reader, spec, policy, pr_number):
    if not isinstance(pr_number, int) or pr_number < 1 or not policy.required_checks or not policy.result_author_ids:
        raise EvidenceError("Configured PR authors and check identities are required")
    repo = f"repos/{spec.project}"
    prefix = f"{repo}/pulls/{pr_number}"
    pr = reader.get(prefix)
    identity = result_identity(pr)
    base, head = pr["base"], pr["head"]
    expected = {(spec.repository_id, spec.base_branch), (spec.repository_id, spec.result_branch)}
    actual = {(base["repo"]["id"], base["ref"]), ((head["repo"] or {}).get("id"), head["ref"])}
    markers = {f"Task: {spec.task_id}", f"Attempt: {spec.attempt_id}", f"Spec: {spec.spec_digest}"}
    if (actual != expected or base["ref"] != spec.base_branch or base["sha"] != spec.base_sha
            or head["ref"] != spec.result_branch or pr["state"] != "open" or pr["draft"]
            or pr["user"]["id"] not in policy.result_author_ids
            or not markers <= set((pr["body"] or "").splitlines())):
        raise EvidenceError("PR does not match the approved result contract")

    head_sha = head["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", head_sha):
        raise EvidenceError("Invalid result SHA")
    comparison = reader.get(f"{repo}/compare/{spec.base_sha}...{head_sha}?per_page=1")
    if comparison["status"] != "ahead" or comparison["merge_base_commit"]["sha"] != spec.base_sha:
        raise EvidenceError("Result does not descend from the approved base")
    branch = reader.get(f"{repo}/git/ref/heads/{quote(spec.result_branch, safe='/')}")
    if branch["object"]["sha"] != head_sha:
        raise EvidenceError("Result branch moved")
    files = reader.get(f"{prefix}/files?per_page=100")
    if not files or len(files) != pr["changed_files"]:
        raise EvidenceError("Incomplete file evidence")
    for file in files:
        paths = [file["filename"]]
        if "previous_filename" in file:
            paths.append(file["previous_filename"])
        if any(not safe_path(path) or not within(path, spec.allowed_paths) for path in paths):
            raise EvidenceError("PR exceeds the approved file scope")
    checks = reader.get(f"{repo}/commits/{head_sha}/check-runs?filter=latest&per_page=100")
    runs = checks["check_runs"]
    if checks["total_count"] != len(runs):
        raise EvidenceError("Incomplete CI evidence")
    for name, app_id in policy.required_checks:
        matches = [run for run in runs if run["name"] == name and (run["app"] or {}).get("id") == app_id]
        if len(matches) != 1 or matches[0]["head_sha"] != head_sha or matches[0]["conclusion"] != "success":
            raise EvidenceError("Required CI is not green on the result SHA")
    fresh = reader.get(prefix)
    if result_identity(fresh) != identity:
        raise EvidenceError("PR identity changed during verification")
    return head_sha


def verify_dependency_base(reader, spec, base_sha, prerequisites):
    from dispatch_contract import is_sha

    if not is_sha(base_sha) or not all(is_sha(sha) for sha in prerequisites):
        raise EvidenceError("Invalid dependent base")
    repo = f"repos/{spec.project}"
    ref = f"{repo}/git/ref/heads/{quote(spec.base_branch, safe='/')}"
    if reader.get(repo)["id"] != spec.repository_id or reader.get(ref)["object"]["sha"] != base_sha:
        raise EvidenceError("Base must equal the protected branch tip")
    for ancestor in {spec.base_sha, *prerequisites} - {base_sha}:
        result = reader.get(f"{repo}/compare/{ancestor}...{base_sha}?per_page=1")
        if result["status"] != "ahead" or result["merge_base_commit"]["sha"] != ancestor:
            raise EvidenceError("Base does not preserve verified history")
    if reader.get(ref)["object"]["sha"] != base_sha:
        raise EvidenceError("Base moved during verification")
