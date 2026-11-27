"""Pact roll simulation of the tb1 module."""

import json
import random
from collections import Counter
from typing import TYPE_CHECKING

import pytest

from modulesKIT.modules.tb1 import pact_roll
from modulesKIT.modules.tb1.pact_roll import MAX_PULLS, PactRoller

if TYPE_CHECKING:
    import pathlib

    from modulesKIT.modules.tb1.api_views import TB1View
    from modulesKIT.modules.tb1.pact_roll import RollResult

FRACTIONAL_RATES = {"B": 45.5, "A": 45.5, "S": 4.5, "SS": 4.5}
ROLLS = 1000


def make_roller(
    tmp_path: "pathlib.Path",
    rates: dict[str, float],
    z_units: list[str],
    *,
    pof: dict[str, list[str]] | None = None,
    specials: dict[str, dict[str, list[str]]] | None = None,
) -> PactRoller:
    """Build a roller over a small pact file.

    Args:
        tmp_path: Where to write the data directory.
        rates: Rates of the `B` floor.
        z_units: Units of the `Z` rarity.
        pof: Units removed once Pact of Fellowship is completed.
        specials: Special pact name -> rarity -> guest units.

    Returns:
        The roller.
    """
    data = tmp_path / "data" / "tb1"
    data.mkdir(parents=True)
    pact = {
        "rarities": ["B", "A", "S", "SS", "Z"],
        "rates": {"B": rates},
        "units": {
            "B": ["b1", "b2"],
            "A": ["a1"],
            "S": ["s1"],
            "SS": ["ss1"],
            "Z": z_units,
            "Pact of Fellowship": pof or {},
            **(specials or {}),
        },
    }
    _ = (data / "pact.json").write_text(json.dumps(pact), encoding="utf-8")
    return PactRoller(data)


@pytest.fixture(name="seeded", autouse=True)
def fixture_seeded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the roller its own seeded generator, leaving the global one alone.

    Args:
        monkeypatch: Restores the `random` module afterwards.
    """
    monkeypatch.setattr(pact_roll, "random", random.Random(1234))


def pulled(results: "list[RollResult]") -> Counter[str]:
    """Count the units of a roll.

    Args:
        results: Output of `roll`.

    Returns:
        Unit name -> times pulled.
    """
    return Counter({unit.name: unit.count for result in results for unit in result.units})


def test_fractional_rates_are_honoured(tmp_path: "pathlib.Path") -> None:
    """4.5% rates give 4.5% (an integer draw used to give 5% and 4%)."""
    roller = make_roller(tmp_path, FRACTIONAL_RATES, z_units=[])

    counts: Counter[str] = Counter()
    for _ in range(ROLLS):
        for result in roller.roll(MAX_PULLS, pof=False, base="B"):
            counts[result.rarity] += result.total

    pulls = ROLLS * MAX_PULLS
    for rarity, rate in FRACTIONAL_RATES.items():
        assert counts[rarity] / pulls == pytest.approx(rate / 100, abs=0.003), rarity


def test_empty_rarity_pool_is_a_clear_error(tmp_path: "pathlib.Path") -> None:
    """Drawing a rarity with no unit left is a `ValueError` (HTTP error message), not a crash."""
    roller = make_roller(tmp_path, {"Z": 100}, z_units=[])

    with pytest.raises(ValueError, match="No unit left"):
        _ = roller.roll(1, pof=False, base="B")


def test_pof_tier_without_a_base_pool_is_refused_at_load(tmp_path: "pathlib.Path") -> None:
    """A PoF tier that is no base tier (a typo) is a clear load error, not a `KeyError`."""
    with pytest.raises(ValueError, match=r"Pact of Fellowship tiers \['X'\] are not base tiers"):
        _ = make_roller(tmp_path, {"Z": 100}, z_units=["z1"], pof={"X": ["x1"]})


def test_pof_units_are_never_pulled(tb1_view: "TB1View") -> None:
    """With PoF completed, none of its units comes out of the real pact."""
    roller = tb1_view.roller
    pof_units = {name for names in roller.pact.pact_of_fellowship.values() for name in names}

    seen: Counter[str] = Counter()
    for _ in range(50):
        seen += pulled(roller.roll(MAX_PULLS, pof=True, base="SS"))

    assert set(seen) & pof_units == set()
    assert seen  # the roll did pull something


def test_pof_units_are_pulled_before_pof(tmp_path: "pathlib.Path") -> None:
    """Without PoF, its units are still in the pool."""
    roller = make_roller(tmp_path, {"Z": 100}, z_units=["z1", "fellow"], pof={"Z": ["fellow"]})

    assert set(pulled(roller.roll(MAX_PULLS, pof=False, base="B"))) == {"z1", "fellow"}
    assert set(pulled(roller.roll(MAX_PULLS, pof=True, base="B"))) == {"z1"}


def test_special_pact_units_join_the_pool(tmp_path: "pathlib.Path") -> None:
    """Every special pact's guests can be pulled, next to the base units."""
    specials = {"Event A": {"Z": ["guest_a"]}, "Event B": {"Z": ["guest_b"]}}
    roller = make_roller(tmp_path, {"Z": 100}, z_units=["z1"], specials=specials)

    assert set(pulled(roller.roll(MAX_PULLS, pof=False, base="B"))) == {
        "z1",
        "guest_a",
        "guest_b",
    }


def test_special_pact_units_do_not_pile_up(tmp_path: "pathlib.Path") -> None:
    """Repeated rolls keep one guest per base unit (hisobot added the guests again each time)."""
    roller = make_roller(tmp_path, {"Z": 100}, z_units=["z1"], specials={"E": {"Z": ["guest"]}})

    seen: Counter[str] = Counter()
    for _ in range(100):
        seen += pulled(roller.roll(MAX_PULLS, pof=False, base="B"))

    assert seen["guest"] / seen.total() == pytest.approx(0.5, abs=0.01)
    assert roller.pact.specials == {"E": {"Z": ["guest"]}}


def test_pof_filter_runs_before_specials(tmp_path: "pathlib.Path") -> None:
    """A guest also listed in PoF stays: PoF removes base units only."""
    roller = make_roller(
        tmp_path, {"Z": 100}, z_units=["z1"], pof={"Z": ["guest"]}, specials={"E": {"Z": ["guest"]}}
    )

    assert set(pulled(roller.roll(MAX_PULLS, pof=True, base="B"))) == {"z1", "guest"}


def test_pools_are_built_once_and_frozen(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rolls reuse the two pools built at load time; those are tuples nothing can extend."""
    roller = make_roller(tmp_path, {"Z": 100}, z_units=["z1"], specials={"E": {"Z": ["guest"]}})
    builds: list[bool] = []

    def build_pool(pof: bool) -> dict[str, tuple[str, ...]]:
        """Record a rebuild.

        Args:
            pof: Whether Pact of Fellowship has been completed.

        Returns:
            An empty pool.
        """
        builds.append(pof)
        return {}

    monkeypatch.setattr(roller, "_build_pool", build_pool)

    assert roller.check(5, pof=True, base="B") is None
    _ = roller.roll(5, pof=False, base="B")

    assert builds == []
    pools = roller._pools  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access
    assert all(isinstance(names, tuple) for pool in pools.values() for names in pool.values())


@pytest.mark.parametrize("base", ["B", " b ", "b"])
def test_base_is_trimmed_and_case_insensitive(tmp_path: "pathlib.Path", base: str) -> None:
    """Users type the rarity freely."""
    roller = make_roller(tmp_path, FRACTIONAL_RATES, z_units=[])

    assert roller.check(5, pof=False, base=base) is None


@pytest.mark.parametrize("base", ["", "Q"])
def test_unknown_base_names_the_expected_rarities(tmp_path: "pathlib.Path", base: str) -> None:
    """An unknown floor says which rarities exist."""
    roller = make_roller(tmp_path, FRACTIONAL_RATES, z_units=[])

    assert roller.check(5, pof=False, base=base) == (
        f"Unknown base rarity: {base!r}, expected one of ['B', 'A', 'S', 'SS', 'Z']"
    )


@pytest.mark.parametrize(("pulls", "accepted"), [(0, False), (1, True), (100, True), (101, False)])
def test_pull_bounds(tmp_path: "pathlib.Path", pulls: int, accepted: bool) -> None:
    """1 to 100 pulls per roll."""
    roller = make_roller(tmp_path, FRACTIONAL_RATES, z_units=[])

    assert (roller.check(pulls, pof=False, base="B") is None) is accepted


def test_render_lists_tiers_in_rarity_order(tmp_path: "pathlib.Path") -> None:
    """One line per tier pulled, lowest first, then the non-binding note."""
    roller = make_roller(tmp_path, {"B": 50, "Z": 50}, z_units=["z1"])

    text = roller.render(roller.roll(10, pof=False, base="B"))

    lines = text.splitlines()
    assert lines[0] == "**Terra Battle Pact Simulation**"
    assert lines[1].startswith("**B (")
    assert lines[2].startswith("**Z (")
    assert lines[-1] == "*NOTE: These pulls are not binding or guaranteed!*"
    assert sum(int(line.split("(")[1].split(")")[0]) for line in lines[1:3]) == 10


def test_render_seeded_output(tmp_path: "pathlib.Path") -> None:
    """A seeded roll (`Random(1234)`, see `seeded`) renders the exact same text every time."""
    roller = make_roller(tmp_path, {"B": 50, "A": 50}, z_units=[])

    assert roller.render(roller.roll(5, pof=False, base="B")) == "\n".join(
        [
            "**Terra Battle Pact Simulation**",
            "**B (2)**: b1 (2)",
            "**A (3)**: a1 (3)",
            "*NOTE: These pulls are not binding or guaranteed!*",
        ]
    )


def test_render_empty(tmp_path: "pathlib.Path") -> None:
    """No result: a plain sentence instead of an empty table."""
    assert make_roller(tmp_path, FRACTIONAL_RATES, z_units=[]).render([]) == "No pulls simulated."
