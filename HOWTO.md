# Contributing to this monorepo

This is the general contribution guide. For hands-on, project-specific instructions:

- [`modulesKIT/HOWTO.md`](modulesKIT/HOWTO.md) — build a new module (start here if that's what you're doing).
- [`LuraminaKIT/HOWTO.md`](LuraminaKIT/HOWTO.md) — contribute to the Discord bot itself.
- [`contractsKIT/HOWTO.md`](contractsKIT/HOWTO.md) — extend the shared contract between the two.

## Setup

See [`INSTALL.md`](INSTALL.md) for the full environment setup (one shared `.venv`, all three projects installed editable).

## Where things live

- [`contractsKIT`](contractsKIT) — shared pydantic contracts (`StandardResponse`, module manifests, rotating-log setup).
- [`modulesKIT`](modulesKIT) — one FastAPI service per bot "module".
- [`LuraminaKIT`](LuraminaKIT) — the Discord bot, discovers modulesKIT modules and proxies commands to them.

A change to `contractsKIT` can affect both of the other projects — check both READMEs' "how it works" sections before changing anything there.

## Style

The codebase follows a consistent set of conventions everywhere:

- Pydantic models for structured data — never raw `dict`s passed around as if they were typed.
- No `typing.Any` — use a real type, or `object` when a value is genuinely unnarrowed at that layer.
- `if TYPE_CHECKING: from ... import X` + a quoted `'X'` annotation for imports used *only* in a type hint (never instantiated/called at runtime in that file).
- Google-style docstrings on every function, private and nested ones included: `Args:` names every parameter, plus `Returns:` / `Yields:` / `Raises:` when the function returns, yields or raises.
- Import a name from the module that defines it (`from contractsKIT.envelope import StandardResponse`), not through a package that re-exports it.
- No dead code, no duplicated logic, no function that only forwards its arguments, cyclomatic complexity at most 10 (radon B), modules of 500 lines at most.
- Logging via lazy `%s`/`%r` placeholders (`logger.info("...%s", value)`) — never f-strings inside a `logger.*()` call. Each file creates its logger with `logging.getLogger(__name__)` and never sets its level: the launcher sets it once for everything (`LOG_LEVEL`, see [`INSTALL.md`](INSTALL.md)).
- No `Path.cwd()` — resolve paths relative to `pathlib.Path(__file__).resolve().parent` instead, so behavior never depends on where a script was launched from.
- Package layout: `pyproject.toml` + src-layout (`<Project>/src/<Project>/...`), no `requirements.txt`. Launcher scripts stay outside `src/`, next to their `config.json`/`data/`/`logs/`.

The docstring, import, dead-code, duplication, complexity and module-length rules, and the ban on strings retyping a first-party module or logger name (take it from the module: `module.logger.name`), are enforced by the test suite itself: `tests/test_conventions.py`, `tests/test_unused.py`, `tests/test_duplication.py` and `tests/test_complexity.py`.

## Commit conventions

This repo follows [Conventional Commits](https://www.conventionalcommits.org/): `<type>(<scope>): <description>`.

- **Types**: `feat`, `fix`, `refactor`, `docs`, `chore`, `style`, `test`, `build`, `ci`, `perf`.
- **Scope**: the project you're changing — `contractsKIT`, `modulesKIT`, or `LuraminaKIT` (comma-separated when a change spans two, e.g. `modulesKIT,LuraminaKIT`). Omit the scope for changes that span the whole repo (e.g. a root `docs:` or `chore:` commit).
- User-visible changes also get a line in [`CHANGELOG.md`](CHANGELOG.md).
- Keep commits scoped to one project/concern where practical — e.g. a new module is `feat(modulesKIT): add <name> module`, not bundled with unrelated bot changes.

Examples from this repo's own history:

```
feat(LuraminaKIT): add host CPU/RAM/GPU metrics to /status
feat(modulesKIT,LuraminaKIT): add llm module and fix multi-word command dispatch
fix(LuraminaKIT): client lifecycle, discovery, replies and /status off the loop
chore(modulesKIT): move tb1 links from the Fandom wiki to terrabattle.wiki.gg
```

## Checks

The root [`pyproject.toml`](pyproject.toml) holds the development configuration for the whole monorepo (it isn't an installable project: the three packages keep their own `pyproject.toml`). Install its tools into the shared venv once (pip 25.1 or newer):

```bash
pip install --group dev
```

Then, from the repository root, before committing:

```bash
ruff check .            # lint (line length 100, Google docstrings, no magic values, ...)
ruff format --check .   # formatting (`ruff format .` applies it)
basedpyright            # type check, "recommended" mode
pytest                  # the test suite
```

All four are expected to pass with no error and no warning. Use `basedpyright`, not `pyright`/`npx pyright`: it's stricter, and a clean `pyright` run doesn't mean a clean `basedpyright` one.

Tests live in [`tests/`](tests), one folder per package (`tests/contractskit/`, `tests/moduleskit/`, `tests/luraminakit/`), plus `tests/test_models.py`, which checks that every pydantic model of the three packages is fully defined, and the convention tests listed under [Style](#style). The whole suite runs in about 2.5 s, uses only loopback servers and never reaches Discord. A bug fix comes with a test that fails without it.

The `dev` group also installs `pytest-asyncio` and `httpx2` (FastAPI's `TestClient`, used by the module tests, runs on it), plus `pylint`, `radon` (complexity) and `vulture` (dead code), configured in the same file, for deeper reviews.

## Before committing

Run the [checks](#checks) above, then the smoke test relevant to what you touched:

- **modulesKIT**: start the module's launcher, `curl` its `/url-list` and any new routes.
- **LuraminaKIT**: drive `DiscordClient.get_modules()`/`on_message()` against a running module (see [`LuraminaKIT/HOWTO.md`](LuraminaKIT/HOWTO.md)'s "Testing without a live Discord connection" for the script) — no need for a live Discord connection to sanity-check dispatch logic.
- **contractsKIT**: since both other projects import it, re-run both of the checks above after any change here.
