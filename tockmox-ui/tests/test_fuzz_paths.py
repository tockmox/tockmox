# SPDX-License-Identifier: Apache-2.0
"""The fuzz workflow runs on a pull request only for the files it lists, so the list must hold every app module
a fuzz target imports, directly or through another module. A missing one would change without being fuzzed.
"""
import ast
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "tockmox-ui"


def module_files(name: str) -> list[Path]:
    """The files under tockmox-ui/ that importing `name` (app, app.x, app.x.y) runs."""
    found, at = [], UI
    for part in name.split("."):
        at = at / part
        found += [f for f in (at / "__init__.py", at.with_suffix(".py")) if f.is_file()]
    return found


def imports(path: Path) -> list[str]:
    package = list(path.relative_to(UI).parts[:-1]) if path.is_relative_to(UI / "app") else []
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            base += node.module.split(".") if node.module else []
            names += [".".join(base)] + [".".join(base + [a.name]) for a in node.names]
    return [n for n in names if n == "app" or n.startswith("app.")]


def reachable() -> set[str]:
    todo, seen = sorted((UI / "fuzz").glob("*.py")), set()
    assert todo, "no fuzz targets under tockmox-ui/fuzz/"
    while todo:
        for name in imports(todo.pop()):
            for f in module_files(name):
                if f not in seen:
                    seen.add(f)
                    todo.append(f)
    return {f.relative_to(ROOT).as_posix() for f in seen}


def test_the_fuzz_workflow_lists_what_the_targets_import():
    text = (ROOT / ".github/workflows/fuzz.yaml").read_text(encoding="utf-8")
    # BaseLoader keeps the key `on` as the string it is.
    paths = yaml.load(text, Loader=yaml.BaseLoader)["on"]["pull_request"]["paths"]
    assert {p for p in paths if p.startswith("tockmox-ui/app/")} == reachable()
    assert {"tockmox-ui/fuzz/**", ".clusterfuzzlite/**", ".github/workflows/fuzz.yaml"} <= set(paths)
