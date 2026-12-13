import re
from pathlib import Path

OWNER = r"[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*"
REPO = r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}"


def canonical_project(value: str) -> str:
    parts = value.split("/")
    if len(parts) == 2:
        owner, repo = parts
        if (len(owner) <= 39 and re.fullmatch(OWNER, owner) and re.fullmatch(REPO, repo)
                and not repo.endswith(".") and not repo.lower().endswith(".git")):
            return value.lower()
    raise ValueError("Expected an unambiguous ASCII owner/repository")


def resolve_checkout(root: Path, registered_path: Path) -> Path:
    """Resolve a trusted registry entry under a protected checkout root."""
    base = root.resolve(strict=True)
    checkout = (base / registered_path).resolve(strict=True)
    if checkout == base or not checkout.is_relative_to(base) or not checkout.is_dir():
        raise ValueError("Checkout must be a directory inside the checkout root")
    return checkout
