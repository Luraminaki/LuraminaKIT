"""No dead code: every definition is used by the code it belongs to.

Every function, class, method and module-level constant of the product (the three packages and
their launchers) is referenced by the product; one only the tests use belongs in a test helper
module. A helper of ``tests/`` is referenced by some test, and a fixture is requested by some
function's parameter. A reference is a name, an attribute, an import, or a word of a string
(annotations in quotes, names looked up by ``getattr``), but never a docstring's word nor a use
inside the definition itself (a function that only calls itself is still dead). Special methods
and tests are exempt, and so are the definitions a framework calls without the project naming
them: :data:`FRAMEWORK_HOOKS` methods, ``on_*`` event handlers of :data:`EVENT_HANDLER_BASES`
subclasses, functions carrying one of :data:`FRAMEWORK_DECORATORS`, and autouse fixtures.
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
#: discord.py dispatches events to the ``on_<event>`` methods of its clients by name, so the
#: prefix exempts a method only in a class deriving from one of these bases.
EVENT_HANDLER_PREFIX = "on_"
EVENT_HANDLER_BASES = {"Client", "AutoShardedClient"}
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
}
#: pytest fixtures are used by parameter name, not called: see :func:`unrequested_fixtures`.
FIXTURE_DECORATOR = "fixture"
TEST_DIR = "tests"
_TEST_PREFIX = "test_"
_DUNDER = "__"
_WORD = re.compile(r"[A-Za-z_]\w*")

Definition = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
_DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _docstrings(tree: ast.AST) -> set[int]:
    """Find the docstrings under a node.

    Args:
        tree: Parsed source or part of it.

    Returns:
        ``id`` of every string constant that is the first statement of a module, class or
        function.
    """
    found: set[int] = set()
    for node in ast.walk(tree):
        first = node.body[0] if isinstance(node, _DOCUMENTED) and node.body else None
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
            found.add(id(first.value))
    return found


def _names(tree: ast.AST, docstrings: set[int]) -> Counter[str]:
    """Count the names used under a node.

    Args:
        tree: Parsed source or part of it.
        docstrings: ``id`` of the string constants that do not count.

    Returns:
        How often each name is read, as a name, an attribute, an import or a word of a string.
    """
    seen: Counter[str] = Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            seen[node.id] += 1
        elif isinstance(node, ast.Attribute):
            seen[node.attr] += 1
        elif isinstance(node, ast.alias):
            seen[node.name.rsplit(".", 1)[-1]] += 1
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            seen.update(_WORD.findall(node.value))
    return seen


def references(sources: "Iterable[str]") -> Counter[str]:
    """Count the names the given Python sources use, their docstrings left out.

    Args:
        sources: Python source texts.

    Returns:
        How often each name is read (see :func:`_names`).
    """
    seen: Counter[str] = Counter()
    for source in sources:
        tree = ast.parse(source)
        seen.update(_names(tree, _docstrings(tree)))
    return seen


def definitions(source: str) -> list[tuple[str, int, int]]:
    """List what a Python source defines and must have a user.

    Args:
        source: Python source text.

    Returns:
        ``(name, line, uses of the name inside the definition itself)`` of its functions,
        classes, methods and module-level constants, the exempt ones (see the module
        docstring) left out.
    """
    tree = ast.parse(source)
    docstrings = _docstrings(tree)
    handlers = _event_handlers(tree)
    found: list[tuple[str, int, int]] = [
        (node.name, node.lineno, _names(node, docstrings)[node.name])
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and not _is_exempt(node, handlers)
    ]
    found.extend(
        (name, node.lineno, _names(node, docstrings)[name]) for name, node in _constants(tree)
    )
    return found


def _event_handlers(tree: ast.Module) -> set[int]:
    """Find the event handlers discord.py dispatches to.

    Args:
        tree: The parsed module.

    Returns:
        ``id`` of every ``on_*`` method of a class deriving from :data:`EVENT_HANDLER_BASES`.
    """
    return {
        id(member)
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and _base_names(node) & EVENT_HANDLER_BASES
        for member in node.body
        if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
        and member.name.startswith(EVENT_HANDLER_PREFIX)
    }


def _base_names(node: ast.ClassDef) -> set[str]:
    """Name a class's bases (``Client`` and ``discord.Client`` both give ``Client``).

    Args:
        node: The class.

    Returns:
        The bases' names.
    """
    names = {b.id for b in node.bases if isinstance(b, ast.Name)}
    return names | {b.attr for b in node.bases if isinstance(b, ast.Attribute)}


def _is_exempt(node: Definition, handlers: set[int]) -> bool:
    """Tell whether a definition needs no caller in the product (see the module docstring).

    Args:
        node: The definition.
        handlers: ``id`` of the module's event handlers (see :func:`_event_handlers`).

    Returns:
        Whether it is special, a test, a framework hook, an event handler, a fixture (checked
        by :func:`unrequested_fixtures`) or framework-decorated.
    """
    if isinstance(node, ast.ClassDef):
        return node.name.startswith(_DUNDER)
    return bool(
        node.name.startswith((_DUNDER, _TEST_PREFIX))
        or id(node) in handlers
        or node.name in FRAMEWORK_HOOKS
        or decorator_names(node) & (FRAMEWORK_DECORATORS | {FIXTURE_DECORATOR})
    )


def _constants(tree: ast.Module) -> list[tuple[str, ast.stmt]]:
    """List a module's top-level assigned names (special ones left out).

    Args:
        tree: The parsed module.

    Returns:
        ``(name, assignment)`` pairs.
    """
    found: list[tuple[str, ast.stmt]] = []
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        found.extend(
            (t.id, node)
            for t in targets
            if isinstance(t, ast.Name) and not t.id.startswith(_DUNDER)
        )
    return found


def unreferenced(defining: "dict[str, str]", others: "Iterable[str]" = ()) -> list[str]:
    """Find the definitions that nothing outside themselves references.

    Args:
        defining: Python source text by its location (for the report); its references count.
        others: More sources whose references count.

    Returns:
        ``location:line name`` of every definition only referenced inside itself, if at all.
    """
    seen = references([*defining.values(), *others])
    return [
        f"{where}:{line} {name}"
        for where, source in defining.items()
        for name, line, own_uses in definitions(source)
        if seen[name] <= own_uses
    ]


def _fixtures(source: str) -> list[tuple[str, int]]:
    """List the fixtures a test source defines that a test must request.

    Args:
        source: Python source text.

    Returns:
        ``(fixture name, line)`` of each, autouse ones left out (pytest applies them unasked).
    """
    found: list[tuple[str, int]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            options = _fixture_options(decorator)
            if options is not None and not _is_true(options.get("autouse")):
                found.append((_constant_text(options.get("name")) or node.name, node.lineno))
    return found


def _fixture_options(decorator: ast.expr) -> "dict[str, ast.expr] | None":
    """Read a ``@pytest.fixture`` / ``@fixture(...)`` decorator's keyword arguments.

    Args:
        decorator: A decorator expression.

    Returns:
        Its keywords by name (empty when bare), or ``None`` if it is not a fixture decorator.
    """
    call = decorator if isinstance(decorator, ast.Call) else None
    target = call.func if call else decorator
    is_fixture = (isinstance(target, ast.Attribute) and target.attr == FIXTURE_DECORATOR) or (
        isinstance(target, ast.Name) and target.id == FIXTURE_DECORATOR
    )
    if not is_fixture:
        return None
    return {k.arg: k.value for k in call.keywords if k.arg} if call else {}


def _constant_text(node: ast.expr | None) -> str:
    """Read a string literal.

    Args:
        node: Expression (or ``None``).

    Returns:
        Its text, or ``""`` if it is not a string literal.
    """
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _is_true(node: ast.expr | None) -> bool:
    """Tell whether an expression is the literal ``True``.

    Args:
        node: Expression (or ``None``).

    Returns:
        Whether it is ``True``.
    """
    return isinstance(node, ast.Constant) and node.value is True


def requested(sources: "Iterable[str]") -> set[str]:
    """Collect every parameter name of the given sources' functions (how fixtures are asked).

    Args:
        sources: Python source texts.

    Returns:
        The names.
    """
    return {
        node.arg
        for source in sources
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.arg)
    }


def unrequested_fixtures(defining: "dict[str, str]") -> list[str]:
    """Find the fixtures no function of the given sources requests.

    Args:
        defining: Test source text by its location (for the report).

    Returns:
        ``location:line name`` of every fixture no parameter names.
    """
    asked = requested(defining.values())
    return [
        f"{where}:{line} {name}"
        for where, source in defining.items()
        for name, line in _fixtures(source)
        if name not in asked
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
    assert unreferenced(product) == []


def test_every_test_helper_is_used() -> None:
    """Every helper of tests/ serves some test."""
    everything = _texts(python_files())
    helpers = {where: text for where, text in everything.items() if where.startswith(TEST_DIR)}
    product = [text for where, text in everything.items() if where not in helpers]
    assert unreferenced(helpers, product) == []


def test_every_fixture_is_requested() -> None:
    """Every fixture of tests/ is a parameter of some test or fixture (or is autouse)."""
    tests = {
        where: text for where, text in _texts(python_files()).items() if where.startswith(TEST_DIR)
    }
    assert unrequested_fixtures(tests) == []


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
        + 'def documented():\n    """Unlike only_in_docstring."""\n'
        + "def only_in_docstring(): ...\n"
        + "def recursive(n):\n    return recursive(n - 1)\n"
        + "class Bot(discord.Client):\n    async def on_message(self, m): ...\n"
        + "@pytest.fixture\ndef checked_as_a_fixture(): ...\n"
    )
    # `ast.walk` order: module level first, then the classes' members.
    assert unreferenced({"m.py": product}) == [
        "m.py:5 dead",
        "m.py:7 hinted",
        "m.py:40 documented",
        "m.py:42 only_in_docstring",
        "m.py:43 recursive",
        "m.py:45 Bot",
        "m.py:11 unread",
        "m.py:12 on_ready",
        "m.py:2 UNUSED",
    ]


def test_planted_unused_fixture_is_found() -> None:
    """A fixture nothing requests is reported; requested, renamed and autouse ones are not."""
    tests = (
        "@pytest.fixture(name='port')\ndef fixture_port(): ...\n"
        + "@pytest.fixture\ndef clock(port): ...\n"
        + "@pytest.fixture(name='spare')\ndef fixture_spare(): ...\n"
        + "@fixture\ndef orphan(): ...\n"
        + "@pytest.fixture(autouse=True)\ndef isolated(): ...\n"
        + "def test_x(clock): ...\n"
    )
    assert unrequested_fixtures({"t.py": tests}) == ["t.py:6 spare", "t.py:8 orphan"]
