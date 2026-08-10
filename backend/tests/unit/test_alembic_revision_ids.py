import ast
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit


_ALEMBIC_VERSION_NUM_WIDTH = 32
_VERSIONS_DIRECTORY = Path(__file__).parents[2] / "alembic" / "versions"


def _assigned_literal(tree: ast.Module, name: str) -> object | None:
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
            if any(isinstance(target, ast.Name) and target.id == name for target in targets):
                value = node.value
                return ast.literal_eval(value) if value is not None else None
    return None


def _revision_values(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (tuple, list)) and all(isinstance(item, str) for item in value):
        return tuple(value)
    raise AssertionError(f"unsupported Alembic revision value: {value!r}")


def test_all_alembic_revision_identifiers_fit_version_num_width() -> None:
    identifiers: list[tuple[Path, str, str]] = []
    for path in sorted(_VERSIONS_DIRECTORY.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for field in ("revision", "down_revision"):
            for value in _revision_values(_assigned_literal(tree, field)):
                identifiers.append((path, field, value))

    assert identifiers
    oversized = [
        f"{path.name}:{field}={value!r} ({len(value)} chars)"
        for path, field, value in identifiers
        if len(value) > _ALEMBIC_VERSION_NUM_WIDTH
    ]
    assert not oversized, "Alembic version_num overflow: " + ", ".join(oversized)
