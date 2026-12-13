#!/usr/bin/env python3
"""Mint a repository-scoped short-lived GitHub App installation token into a file."""
import argparse
import base64
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("Expected a positive numeric GitHub ID")
    return number


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def mint(args):
    now = int(time.time())
    header = b64(b'{"alg":"RS256","typ":"JWT"}')
    payload = b64(json.dumps({"iss": str(args.app), "iat": now - 60, "exp": now + 480}).encode())
    content = header + b"." + payload
    signature = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(args.key.resolve())],
        input=content, stdout=subprocess.PIPE, check=True,
    ).stdout
    jwt = (content + b"." + b64(signature)).decode("ascii")
    permissions = ({"contents": "read", "pull_requests": "read", "checks": "read"}
                   if args.scope == "reader" else {"contents": "write", "pull_requests": "write"})
    if args.scope == "dispatcher" and len(args.repo) != 1:
        raise ValueError("Dispatcher token requires exactly one dispatch repository")
    request = Request(
        f"https://api.github.com/app/installations/{args.installation}/access_tokens",
        data=json.dumps({"repository_ids": args.repo, "permissions": permissions}).encode(),
        headers={"Authorization": f"Bearer {jwt}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            result = json.loads(response.read(256 * 1024))
    except HTTPError as exc:
        raise SystemExit(f"GitHub refused installation token minting (HTTP {exc.code})") from None
    token = result["token"]
    grants = result["permissions"]
    if (not isinstance(token, str) or not token.startswith("ghs_")
            or any(grants.get(name) != level for name, level in permissions.items())
            or any(name not in set(permissions) | {"metadata"} for name in grants)
            or grants.get("metadata", "read") != "read"
            or {repo["id"] for repo in result.get("repositories", [])} != set(args.repo)):
        raise ValueError("GitHub returned unexpected token grants")
    return token, result["expires_at"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=["reader", "dispatcher"], required=True)
    parser.add_argument("--app", type=positive, required=True)
    parser.add_argument("--installation", type=positive, required=True)
    parser.add_argument("--repo", type=positive, action="append", required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--group", type=positive, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0 or args.key.stat().st_uid != 0 or args.key.stat().st_mode & 0o077:
        parser.error("Run as root with a private root-owned GitHub App key")
    token, expiry = mint(args)
    with tempfile.NamedTemporaryFile(dir=args.output.parent, delete=False) as output:
        try:
            output.write(token.encode("ascii") + b"\n")
            output.flush()
            os.fsync(output.fileno())
            os.fchown(output.fileno(), 0, args.group)
            os.fchmod(output.fileno(), 0o440)
            os.replace(output.name, args.output)
        finally:
            Path(output.name).unlink(missing_ok=True)
    print(f"Scoped installation token installed. Expires {expiry}.")


if __name__ == "__main__":
    main()
