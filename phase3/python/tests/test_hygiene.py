import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "agentrelay_config"
ALLOWED_IMPORTS = {"dataclasses", "enum", "re", "uuid", "json", "hashlib", "unicodedata", "urllib", "pathlib",
                   "agentrelay_config", "typing"}


def test_package_has_no_network_process_environment_or_credential_surface():
    for path in PACKAGE.glob("*.py"):
        tree = ast.parse(path.read_text())
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
        imported.discard("")
        assert imported <= ALLOWED_IMPORTS, (path.name, imported - ALLOWED_IMPORTS)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree)
                                                                                if isinstance(n, ast.Attribute)}
        for forbidden in ("environ", "getenv", "socket", "subprocess", "urlopen", "requests", "open"):
            assert forbidden not in names, (path.name, forbidden)


def test_urllib_is_only_used_to_parse():
    uses = [p.name for p in PACKAGE.glob("*.py") if "urllib" in p.read_text()]
    assert uses == ["conversations.py"]
    assert "urlsplit" in (PACKAGE / "conversations.py").read_text() and "urlopen" not in (PACKAGE / "conversations.py").read_text()
