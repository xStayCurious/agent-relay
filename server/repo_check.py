"""Existing-repository onboarding: what the relay's GitHub token can see and do in a repository, what the
repository builds with, and which of its own CI workflows can verify agent branches.

Read-only. Nothing here writes to GitHub; adding missing CI is a separate owner-approved step in autopilot.
"""

import base64
import re

import yaml

AGENT_BRANCH = "agent/t1-0123456789ab"  # the shape of every task branch the relay creates
AGENTRELAY_WORKFLOW = ".github/workflows/agentrelay.yml"
TREE_LIMIT = 4000

# Problems that stop onboarding; the owner fixes them and asks for a re-check. Others are warnings.
BLOCKING = {"token_invalid", "token_forbidden", "repo_inaccessible", "repo_moved", "archived", "no_write_role",
            "branch_missing", "tree_too_large", "actions_unreadable", "github_unreachable"}

FIXES = {
    "token_invalid": "Replace the Projects GitHub token on the relay (/etc/agentrelay/projects-github.token), restart the relay, then tap Re-check.",
    "token_forbidden": "Grant the Projects token the listed permissions for this repository (GitHub Settings → Developer settings → Fine-grained tokens), then tap Re-check.",
    "repo_inaccessible": "Check the owner/name. For a fine-grained token, add this repository under Repository access (the token's resource owner must be the repository owner, and an organization may need to approve it). Then tap Re-check.",
    "repo_moved": "The repository was renamed or transferred. Change the project's repository to the new owner/name.",
    "archived": "Unarchive the repository on GitHub, then tap Re-check.",
    "no_write_role": "Give the token's account write access to the repository, then tap Re-check.",
    "branch_missing": "Push at least one commit to the default branch (an empty repository has none), then tap Re-check.",
    "tree_too_large": "The repository is larger than relay-applied edits support. Use Agent push delivery with a Codex environment.",
    "actions_unreadable": "Grant the Projects token Actions: Read for this repository, then tap Re-check.",
    "github_unreachable": "The relay could not reach GitHub. Check the Pi's network, then tap Re-check.",
    "no_workflow": "Approve adding the AgentRelay workflow, or add a workflow that runs on push to agent/** branches or on pull requests, then tap Re-check.",
}


def problem(code, operation, message):
    return {"code": code, "operation": operation, "message": message, "fix": FIXES.get(code, ""),
            "blocking": code in BLOCKING}


# ---- build detection -------------------------------------------------------------------------

def detect_build(paths):
    """The repository's build system from its file names only. Returns (build, markers)."""
    names = set(paths)
    base = {p.rsplit("/", 1)[-1] for p in paths}
    markers = sorted(m for m in ("gradlew", "settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts",
                                 "AndroidManifest.xml", "package.json", "pyproject.toml", "setup.py", "requirements.txt",
                                 "Makefile", "build.sh", "Cargo.toml", "go.mod", "pom.xml", "CMakeLists.txt")
                     if m in names or (m == "AndroidManifest.xml" and m in base))
    if "AndroidManifest.xml" in base and any(m.startswith(("settings.gradle", "build.gradle")) for m in markers):
        return "android", markers
    if "package.json" in names:
        return "node", markers
    if {"pyproject.toml", "setup.py", "requirements.txt"} & names or any(p.endswith(".py") for p in paths):
        return "python", markers
    return "generic", markers


def existing_workflow(build, markers):
    """A conservative workflow for a repository the relay did not create. It runs only on agent/** branches and
    does not require an artifact."""
    head = ("name: AgentRelay\non:\n  push:\n    branches: ['agent/**']\npermissions:\n  contents: read\njobs:\n"
            "  build:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n        with:\n"
            "          persist-credentials: false\n")
    upload = ("      - uses: actions/upload-artifact@v4\n        with:\n          name: build\n          path: {path}\n"
              "          if-no-files-found: ignore\n")
    if build == "android":
        return head + (
            "      - uses: actions/setup-java@v4\n        with:\n          distribution: temurin\n          java-version: '17'\n"
            "      - uses: gradle/actions/setup-gradle@v4\n"
            "      - run: chmod +x ./gradlew && ./gradlew assembleDebug\n") + upload.format(path="'**/build/outputs/apk/**/*.apk'")
    if build == "python":
        return head + (
            "      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.12'\n"
            "      - run: if [ -f requirements.txt ]; then pip install -r requirements.txt; fi; "
            "if [ -f pyproject.toml ]; then pip install -e . || true; fi; pip install pytest\n"
            "      - run: if [ -d tests ] || compgen -G 'test_*.py' || compgen -G '*/test_*.py'; then pytest -q; else python -m compileall -q .; fi\n")
    if build == "node":
        return head + (
            "      - uses: actions/setup-node@v4\n        with:\n          node-version: '22'\n"
            "      - run: if [ -f package-lock.json ]; then npm ci; else npm install; fi\n"
            "      - run: npm run build --if-present && npm test --if-present\n") + upload.format(path="|\n            dist/\n            build/")
    return head + (
        "      - run: if [ -f build.sh ]; then bash build.sh; elif [ -f Makefile ]; then make; "
        "else echo 'No build.sh or Makefile: this check only confirms the branch checks out.'; fi\n")


def workflow_summary(build, markers):
    if build == "android":
        return "sets up Java 17 and runs ./gradlew assembleDebug"
    if build == "python":
        return "installs requirements and runs pytest (or a compile check when there are no tests)"
    if build == "node":
        return "runs npm install, npm run build and npm test when present"
    if "build.sh" in markers or "Makefile" in markers:
        return "runs build.sh or make"
    return "only checks out the branch: no build or tests were detected"


# ---- workflow triggers -----------------------------------------------------------------------

def glob(pattern):
    """GitHub's branch filter glob: * stops at /, ** does not."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def matches(filters, ignore, branch):
    """GitHub semantics for branches / branches-ignore, including ! negation in branches."""
    if ignore is not None:
        return not any(glob(str(p)).match(branch) for p in as_list(ignore))
    if filters is None:
        return True
    result = False
    for p in as_list(filters):
        p = str(p)
        if p.startswith("!"):
            if glob(p[1:]).match(branch):
                result = False
        elif glob(p).match(branch):
            result = True
    return result


def as_list(value):
    return value if isinstance(value, list) else [value]


def triggers(text, default_branch):
    """How a workflow would run for a relay task: on push of agent/** branches, or on a pull request into the
    default branch. Returns {events, push, pull_request, paths_filtered, error}."""
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return {"events": [], "push": False, "pull_request": False, "paths_filtered": False,
                "error": f"Unreadable YAML: {str(exc)[:120]}"}
    if not isinstance(doc, dict):
        return {"events": [], "push": False, "pull_request": False, "paths_filtered": False, "error": "Not a workflow"}
    on = doc.get("on", doc.get(True))  # YAML 1.1 reads a bare `on:` key as true
    if isinstance(on, str):
        on = {on: None}
    elif isinstance(on, list):
        on = {str(e): None for e in on}
    elif not isinstance(on, dict):
        on = {}
    push, pull = on.get("push"), on.get("pull_request")
    filtered = False
    runs_push = runs_pull = False
    if "push" in on:
        spec = push if isinstance(push, dict) else {}
        if spec.get("tags") is not None and spec.get("branches") is None and spec.get("branches-ignore") is None:
            runs_push = False  # tags-only push filter
        else:
            runs_push = matches(spec.get("branches"), spec.get("branches-ignore"), AGENT_BRANCH)
        filtered |= runs_push and (spec.get("paths") is not None or spec.get("paths-ignore") is not None)
    if "pull_request" in on:
        spec = pull if isinstance(pull, dict) else {}
        types = spec.get("types")
        runs_pull = (types is None or {"opened", "synchronize"} <= set(as_list(types))) and matches(
            spec.get("branches"), spec.get("branches-ignore"), default_branch)
        filtered |= runs_pull and (spec.get("paths") is not None or spec.get("paths-ignore") is not None)
    return {"events": sorted(str(k) for k in on), "push": runs_push, "pull_request": runs_pull,
            "paths_filtered": filtered, "error": None}


# ---- the inspection --------------------------------------------------------------------------

async def inspect(github, repo, error_type, private=None):
    """Report on repo for the relay's token. Never raises for GitHub answers; each failed call becomes a problem
    naming the operation."""
    report = {"repository": repo, "ok": False, "problems": [], "warnings": [], "login": None, "id": None,
              "full_name": None, "private": None, "default_branch": None, "head": None, "permissions": None,
              "build": None, "markers": [], "files": 0, "top": [], "workflows": [], "workflow": None,
              "suggested_workflow": None}

    def fail(code, operation, exc_or_text):
        report["problems"].append(problem(code, operation, str(exc_or_text)[:400]))
        return report

    def classify(exc):
        status = getattr(exc, "status", 0)
        return {0: "github_unreachable", 401: "token_invalid", 403: "token_forbidden"}.get(status)

    try:
        report["login"] = await github.login()
    except error_type as exc:
        return fail(classify(exc) or "token_invalid", "GET /user (token check)", exc)
    try:
        info = await github.call("GET", f"/repos/{repo}")
    except error_type as exc:
        if exc.status in (301, 302, 307):
            return fail("repo_moved", f"GET /repos/{repo}", exc)
        if exc.status == 404:
            owner = repo.split("/")[0]
            who = ("" if owner.lower() == (report["login"] or "").lower()
                   else f" The token belongs to {report['login']}; {owner} must also grant it access.")
            return fail("repo_inaccessible", f"GET /repos/{repo}",
                        f"GitHub answered 404: {repo} does not exist, or the relay's token cannot see it.{who}")
        return fail(classify(exc) or "repo_inaccessible", f"GET /repos/{repo}", exc)
    report.update(id=info.get("id"), full_name=info.get("full_name"), private=info.get("private"),
                  default_branch=info.get("default_branch"), permissions=info.get("permissions"))
    if (info.get("full_name") or "").lower() != repo.lower():
        return fail("repo_moved", f"GET /repos/{repo}", f"GitHub now names it {info.get('full_name')}.")
    if info.get("archived"):
        fail("archived", f"GET /repos/{repo}", f"{repo} is archived (read-only).")
    perms = info.get("permissions")
    if isinstance(perms, dict) and perms.get("push") is False:
        fail("no_write_role", f"GET /repos/{repo}", f"{report['login']} has read-only access to {repo}.")
    if private is not None and info.get("private") != private:
        report["warnings"].append(f"{repo} is {'private' if info.get('private') else 'public'}; the project now follows GitHub.")
    branch = info.get("default_branch") or "main"
    try:
        report["head"] = await github.head(repo, branch)
    except error_type as exc:
        if exc.status in (404, 409):
            return fail("branch_missing", f"GET /repos/{repo}/git/ref/heads/{branch}",
                        f"The default branch {branch} has no commits (GitHub {exc.status}).")
        return fail(classify(exc) or "branch_missing", f"GET /repos/{repo}/git/ref/heads/{branch}", exc)
    try:
        tree = await github.call("GET", f"/repos/{repo}/git/trees/{report['head']}?recursive=1")
    except error_type as exc:
        return fail(classify(exc) or "token_forbidden", f"GET /repos/{repo}/git/trees/{report['head'][:12]}", exc)
    paths = [i["path"] for i in tree.get("tree", []) if i.get("type") == "blob"]
    report["files"] = len(paths)
    report["top"] = sorted({p.split("/")[0] + ("/" if "/" in p else "") for p in paths})[:40]
    if tree.get("truncated") or len(paths) > TREE_LIMIT:
        fail("tree_too_large", f"GET /repos/{repo}/git/trees", f"{repo} has more files than the relay reads ({TREE_LIMIT}).")
    report["build"], report["markers"] = detect_build(paths)
    try:
        listed = (await github.call("GET", f"/repos/{repo}/actions/workflows?per_page=100")).get("workflows", [])
    except error_type as exc:
        if exc.status in (401, 403):
            return fail("actions_unreadable", f"GET /repos/{repo}/actions/workflows", exc)
        listed = []
        report["warnings"].append(f"GET /repos/{repo}/actions/workflows: {exc}")
    for w in listed:
        path = w.get("path") or ""
        row = {"path": path, "name": w.get("name") or path, "state": w.get("state")}
        if not path.startswith(".github/workflows/"):
            continue  # dynamic workflows (Dependabot, CodeQL default setup) are not repository files
        try:
            item = await github.call("GET", f"/repos/{repo}/contents/{path}?ref={report['head']}")
            text = base64.b64decode(item.get("content") or "").decode("utf-8", "replace")
            row.update(triggers(text, branch))
        except error_type as exc:
            row.update(events=[], push=False, pull_request=False, paths_filtered=False,
                       error=f"GET contents/{path}: {exc}")
        row["eligible"] = row.get("state") == "active" and (row["push"] or row["pull_request"])
        if row.get("state") != "active":
            row["reason"] = "disabled on GitHub"
        elif row.get("error"):
            row["reason"] = row["error"]
        elif row["eligible"]:
            row["reason"] = ("runs on agent branches" if row["push"] else "runs on pull requests") + (
                " (only when its listed paths change)" if row["paths_filtered"] else "")
        else:
            row["reason"] = f"does not run on push to agent/** or on pull requests into {branch}"
        report["workflows"].append(row)
    eligible = [w for w in report["workflows"] if w["eligible"]]
    preferred = sorted(eligible, key=lambda w: (w["paths_filtered"], not w["push"],
                                                not re.search(r"build|ci|test|check", w["path"], re.I), w["path"]))
    if preferred:
        report["workflow"] = preferred[0]["path"]
        if preferred[0]["paths_filtered"]:
            report["warnings"].append(f"{preferred[0]['path']} runs only when its listed paths change; a task touching "
                                      "other files gets no build and pauses after 30 minutes.")
    else:
        report["suggested_workflow"] = {"path": AGENTRELAY_WORKFLOW, "build": report["build"],
                                        "summary": workflow_summary(report["build"], report["markers"])}
        report["warnings"].append(problem("no_workflow", f"GET /repos/{repo}/actions/workflows",
                                          "No active workflow runs on agent branches or pull requests.")["fix"])
    report["ok"] = not any(p["blocking"] for p in report["problems"])
    return report
