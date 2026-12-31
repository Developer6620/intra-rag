import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parent.parent / "intrarag"

# Layer -> the layers it may import. composition.py and cli.py sit outside them.
ALLOWED = {
    "domain": {"domain"},
    "application": {"domain", "application"},
    "infrastructure": {"domain", "application", "infrastructure"},
    "web": {"domain", "application", "web"},
}
FRAMEWORKS = {
    "fastapi", "starlette", "pydantic", "requests", "qdrant_client", "pymysql",
    "sqlglot", "pypdf", "watchdog", "cryptography", "dotenv", "uvicorn",
}  # fmt: skip


def imports(file: Path):
    """Yield (layer inside the package or None, top module) for each import."""
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level:
            inside = node.module or ""
            yield (file.parent.name if node.level == 1 else inside.split(".")[0]), ""
        elif isinstance(node, ast.ImportFrom):
            yield None, node.module.split(".")[0]
        elif isinstance(node, ast.Import):
            for name in node.names:
                yield None, name.name.split(".")[0]


@pytest.mark.parametrize("layer", ALLOWED)
def test_dependencies_point_inward(layer):
    for file in (PACKAGE / layer).glob("*.py"):
        for inner, module in imports(file):
            assert inner is None or inner in ALLOWED[layer], f"{file.name} imports {inner}"
            if layer in ("domain", "application"):
                assert module not in FRAMEWORKS, f"{file.name} imports {module}"
