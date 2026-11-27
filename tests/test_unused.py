"""No dead code: every definition is used by the code it belongs to.

Every function, class, method and module-level constant of the product (the three packages and
their launchers) is referenced by the product; one only the tests use belongs in a test helper
module. A helper of ``tests/`` is referenced by some test. A reference is a name, an attribute,
an import, or a word of a string (annotations in quotes, names looked up by ``getattr``).
Special methods and tests are exempt, and so are the definitions a framework calls without the
project naming them: :data:`FRAMEWORK_HOOKS` methods, ``on_*`` discord.py event handlers, and
functions carrying one of :data:`FRAMEWORK_DECORATORS`.
"""

import ast
import re
from collections import Counter
from typing import TYPE_CHECKING

from tests.test_conventions import ROOT, decorator_names, is_test_path, python_files

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

#: Methods a framework calls by name. discord.py's ``Client`` runs ``setup_hook`` once at
#: login and ``close`` on shutdown; ``http.server`` dispatches a GET to ``do_GET`` (looked up
#: with ``getattr``: the base class has no ``do_GET`` that ``@override`` could mark).
FRAMEWORK_HOOKS = {"setup_hook", "close", "do_GET"}
#: discord.py dispatches events to the client's ``on_<event>`` methods by name.
EVENT_HANDLER_PREFIX = "on_"
#: Decorators whose function is called by a framework, not by the project.
FRAMEWORK_DECORATORS = {
    # FastAPI route handlers: `@router.get(...)`, `@app.post(...)`...
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
    "options",
    "api_route",
    # discord.py slash commands registered with `@tree.command(...)`.
    "command",
    # Overrides of a library base class, called by the library (`typing.override`).
    "override",
    # Pydantic runs its validators while building a model.
    "field_validator",
    "model_validator",
    # pytest injects fixtures by parameter name.
    "fixture",
}
TEST_DIR = "tests"
_TEST_PREFIX = "test_"
_DUNDER = "__"
_WORD = re.compile(r"[A-Za-z_]\w*")


def references(sources: "Iterable[str]") -> Counter[str]:
    """Count the names the given Python sources use.

    Args:
        sources: Python source texts.

    Returns:
        How often each name is read, as a name, an attribute, an import or a word of a string.
    """
    seen: Counter[str] = Counter()
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                seen[node.id] += 1
            elif isinstance(node, ast.Attribute):
                seen[node.attr] += 1
            elif isinstance(node, ast.alias):
                seen[node.name.rsplit(".", 1)[-1]] += 1
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                seen.update(_WORD.findall(node.value))
    return seen


def definitions(source: str) -> list[tuple[str, int]]:
    """List what a Python source defines and must have a user.

    Args:
        source: Python source text.

    Returns:
        ``(name, line)`` of its functions, classes, methods and module-level constants, the
        exempt ones (see the module docstring) left out.
    """
    tree = ast.parse(source)
    found = [
        (node.name, node.lineno)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and not _is_exempt(node)
    ]
    found.extend(_constants(tree))
    return found


def _is_exempt(node: "ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef") -> bool:
    """Tell whether a definition needs no caller in the product (see the module docstring).

    Args:
        node: The definition.

    Returns:
        Whether it is special, a test, a framework hook, an event handler or framework-decorated.
    """
    if isinstance(node, ast.ClassDef):
        return node.name.startswith(_DUNDER)
    return bool(
        node.name.startswith((_DUNDER, _TEST_PREFIX, EVENT_HANDLER_PREFIX))
        or node.name in FRAMEWORK_HOOKS
        or decorator_names(node) & FRAMEWORK_DECORATORS
    )


def _constants(tree: ast.Module) -> list[tuple[str, int]]:
    """List a module's top-level assigned names (special ones left out).

    Args:
        tree: The parsed module.

    Returns:
        ``(name, line)`` pairs.
    """
    found: list[tuple[str, int]] = []
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        found.extend(
            (t.id, node.lineno)
            for t in targets
            if isinstance(t, ast.Name) and not t.id.startswith(_DUNDER)
        )
    return found


def unreferenced(defining: "dict[str, str]", using: "Iterable[str]") -> list[str]:
    """Find the definitions that no user source references.

    Args:
        defining: Python source text by its location (for the report).
        using: The sources whose references count.

    Returns:
        ``location:line name`` of every definition nothing references.
    """
    seen = references(using)
    return [
        f"{where}:{line} {name}"
        for where, source in defining.items()
        for name, line in definitions(source)
        if not seen[name]
    ]


def _texts(paths: "Iterable[Path]") -> dict[str, str]:
    """Read source files, keyed by their path from the repository root.

    Args:
        paths: Files to read.

    Returns:
        Text by relative path.
    """
    return {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8") for p in paths}


def test_every_product_definition_is_used_by_the_product() -> None:
    """Nothing in the packages or their launchers is dead, or kept alive by the tests alone."""
    product = _texts(p for p in python_files() if not is_test_path(p))
    assert unreferenced(product, product.values()) == []


def test_every_test_helper_is_used() -> None:
    """Every helper of tests/ serves some test."""
    everything = _texts(python_files())
    helpers = {where: text for where, text in everything.items() if where.startswith(TEST_DIR)}
    assert unreferenced(helpers, everything.values()) == []


def test_planted_dead_code_is_found() -> None:
    """The rules catch what they claim to, and spare what is exempt."""
    product = (
        "LIMIT = 3\nUNUSED = 4\n"
        + "def used():\n    return LIMIT\n"
        + "def dead():\n    return used()\n"
        + "def hinted() -> 'Kept': ...\n"
        + "class Kept:\n    def __len__(self): return 0\n"
        + "    @property\n    def unread(self): ...\n"
        + "    def on_ready(self): ...\n"
        + "".join(f"    def {hook}(self): ...\n" for hook in sorted(FRAMEWORK_HOOKS))
        + "".join(
            f"    @x.{decorator}()\n    def by_{decorator}(self): ...\n"
            for decorator in sorted(FRAMEWORK_DECORATORS)
        )
    )
    assert unreferenced({"m.py": product}, [product]) == [
        "m.py:5 dead",
        "m.py:7 hinted",
        "m.py:11 unread",
        "m.py:2 UNUSED",
    ]
