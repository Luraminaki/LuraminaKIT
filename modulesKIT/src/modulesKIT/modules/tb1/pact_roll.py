#!/usr/bin/env python3
"""TB1 pact-roll simulator, ported from hisobot's `tb1roll.js`.

Rates and unit pools come from `data/tb1/pact.json` (community-estimated,
copied from hisobot as-is). Unlike the original JS command, which mutated the
loaded pact data in place on every call (so special-pact units kept piling up
across repeated rolls until the process restarted), `_build_pool` works on a
fresh copy every time.

`pact.json`'s three special-pact overlays (`"Arachnobot's Tale"`,
`"Vengeful Heart"`, `"Death of Shay and Arionne"`) each added a few guest units
to the pool during their own limited-time banner, back when the game was live.
hisobot let you opt into any subset of them via a `specials` argument -- but by
the time the game was discontinued, all three banners had run concurrently, so
no combination other than "all three" ever reflected a real, live pool state.
`_build_pool` merges all three in unconditionally instead of taking a selection.

@author: Luraminaki
"""

import json
import logging
import random
from collections import Counter
from typing import TYPE_CHECKING, ClassVar, Self, cast

from pydantic import BaseModel, ConfigDict, model_validator

if TYPE_CHECKING:
    import pathlib

logger = logging.getLogger(__name__)

BASE_TIERS = ("B", "A", "S", "SS", "Z")
POF_KEY = "Pact of Fellowship"

MIN_PULLS = 1
MAX_PULLS = 100


class PactPool(BaseModel):
    """Parsed contents of `pact.json`.

    Attributes:
        rarities: Rarity tiers, lowest to highest (e.g. `["B","A","S","SS","Z"]`).
        rates: Floor rarity -> {rarity: percentage chance}, sums to 100 per floor.
        base_units: Rarity -> unit names always in the pool.
        pact_of_fellowship: Rarity -> unit names removed once PoF is completed.
        specials: Special pact name -> {rarity: unit names}, all unconditionally merged
            into every roll's pool.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True)

    rarities: list[str]
    rates: dict[str, dict[str, float]]
    base_units: dict[str, list[str]]
    pact_of_fellowship: dict[str, list[str]]
    specials: dict[str, dict[str, list[str]]]

    @model_validator(mode="after")
    def _pof_tiers_are_base_tiers(self) -> Self:
        """Refuse a PoF tier with no base pool, at load time rather than on a roll.

        Returns:
            The pool, unchanged.

        Raises:
            ValueError: A `Pact of Fellowship` tier is not one of the base tiers.
        """
        unknown = sorted(set(self.pact_of_fellowship) - set(self.base_units))
        if unknown:
            raise ValueError(
                f"{POF_KEY} tiers {unknown} are not base tiers ({', '.join(BASE_TIERS)})"
            )
        return self

    @classmethod
    def from_file(cls, path: "pathlib.Path") -> "PactPool":
        """Load and reshape `pact.json` into a `PactPool`.

        `units` in the source file mixes the 5 base rarity tiers with the PoF and
        special-pact overlays under the same dict; this splits them apart.

        Args:
            path: Path to the pact data file.

        Returns:
            The parsed pact pool.
        """
        # `units` mixes two shapes: base tiers map straight to a name list, while
        # the PoF/special-pact overlays nest one level deeper (rarity -> names) --
        # a real heterogeneous dict, not just an under-annotated uniform one, so
        # each access below is cast to the shape that key is actually known to have.
        raw: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        units_raw = cast("dict[str, list[str] | dict[str, list[str]]]", raw["units"])
        overlay_keys = [key for key in units_raw if key not in BASE_TIERS and key != POF_KEY]

        return cls(
            rarities=cast("list[str]", raw["rarities"]),
            rates=cast("dict[str, dict[str, float]]", raw["rates"]),
            base_units={tier: cast("list[str]", units_raw[tier]) for tier in BASE_TIERS},
            pact_of_fellowship=cast("dict[str, list[str]]", units_raw[POF_KEY]),
            specials={key: cast("dict[str, list[str]]", units_raw[key]) for key in overlay_keys},
        )


class PulledUnit(BaseModel):
    """A unit pulled one or more times within the same rarity tier.

    Attributes:
        name: Unit name.
        count: Number of times it was pulled.
    """

    name: str
    count: int


class RollResult(BaseModel):
    """Roll results for a single rarity tier.

    Attributes:
        rarity: The rarity tier.
        units: Units pulled at this tier, each with its pull count.
    """

    rarity: str
    units: list[PulledUnit]

    @property
    def total(self) -> int:
        """Total number of pulls landed at this tier."""
        return sum(unit.count for unit in self.units)


class PactRoller:
    """Simulates TB1 pact rolls against the community-estimated rates in `pact.json`."""

    def __init__(self, data_dir: "pathlib.Path") -> None:
        """Load the pact data file.

        Args:
            data_dir: The tb1 module's data folder.
        """
        data_path = data_dir / "pact.json"
        self.pact: PactPool = PactPool.from_file(data_path)
        # Both possible pools, built once: a roll used to rebuild its pool three times.
        # Tuples, so a roll can never alter the shared pool.
        self._pools: dict[bool, dict[str, tuple[str, ...]]] = {
            pof: self._build_pool(pof) for pof in (False, True)
        }

    def _build_pool(self, pof: bool) -> dict[str, tuple[str, ...]]:
        """Build the unit pool, PoF units removed and special-pact units added.

        Args:
            pof: Whether Pact of Fellowship has been completed.

        Returns:
            Rarity -> candidate unit names.
        """
        pool: dict[str, list[str]] = {
            tier: list(names) for tier, names in self.pact.base_units.items()
        }

        if pof:
            for tier, pof_units in self.pact.pact_of_fellowship.items():
                pool[tier] = [unit for unit in pool[tier] if unit not in pof_units]

        for special_units in self.pact.specials.values():
            for tier, units in special_units.items():
                pool.setdefault(tier, []).extend(units)

        return {tier: tuple(names) for tier, names in pool.items()}

    def check(self, pulls: int, pof: bool, base: str) -> str | None:
        """Tell what's wrong with a roll request, if anything.

        Args:
            pulls: Number of rolls to simulate.
            pof: Whether Pact of Fellowship has been completed (excludes its units).
            base: Lowest remaining rarity in the player's pool (any casing).

        Returns:
            The problem, worded for the user, or `None` if the roll can be made.
        """
        if not MIN_PULLS <= pulls <= MAX_PULLS:
            return f"pulls must be between {MIN_PULLS} and {MAX_PULLS}, got {pulls}"
        rates = self.pact.rates.get(base.strip().upper())
        if rates is None:
            return f"Unknown base rarity: {base!r}, expected one of {self.pact.rarities}"
        pool = self._pools[pof]
        empty = [rarity for rarity, rate in rates.items() if rate > 0 and not pool.get(rarity)]
        if empty:
            return f"No unit left in the pool at rarity {', '.join(empty)}"
        return None

    def roll(self, pulls: int, pof: bool, base: str) -> list[RollResult]:
        """Simulate `pulls` pact rolls.

        Args:
            pulls: Number of rolls to simulate, 1-100.
            pof: Whether Pact of Fellowship has been completed (excludes its units).
            base: Lowest remaining rarity in the player's pool (`B`/`A`/`S`/`SS`/`Z`).

        Returns:
            One `RollResult` per rarity that was actually pulled, in `pact.rarities` order.

        Raises:
            ValueError: If the arguments are invalid (see `check`): callers check first.
        """
        problem = self.check(pulls, pof, base)
        if problem is not None:
            raise ValueError(problem)

        pool = self._pools[pof]
        rates = self.pact.rates[base.strip().upper()]

        # Weighted draw on the real (fractional) rates: an integer draw in [0, 100)
        # rounded 4.5% rates to 4% or 5% depending on their position in the table.
        tallies: dict[str, Counter[str]] = {}
        for rarity in random.choices(list(rates), weights=list(rates.values()), k=pulls):
            tallies.setdefault(rarity, Counter())[random.choice(pool[rarity])] += 1

        return [
            RollResult(
                rarity=rarity,
                units=[
                    PulledUnit(name=name, count=count) for name, count in tallies[rarity].items()
                ],
            )
            for rarity in self.pact.rarities
            if rarity in tallies
        ]

    def render(self, results: list[RollResult]) -> str:
        """Render roll results as markdown text.

        Args:
            results: Output of `roll`.

        Returns:
            Markdown-formatted summary, one line per rarity that was pulled.
        """
        if not results:
            return "No pulls simulated."

        lines = [
            f"**{result.rarity} ({result.total})**: "
            + ", ".join(f"{unit.name} ({unit.count})" for unit in result.units)
            for result in results
        ]

        return "\n".join(
            [
                "**Terra Battle Pact Simulation**",
                *lines,
                "*NOTE: These pulls are not binding or guaranteed!*",
            ]
        )
