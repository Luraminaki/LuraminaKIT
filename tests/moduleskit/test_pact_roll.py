"""Pact roll simulation of the tb1 module."""

import json
import random
from collections import Counter
from typing import TYPE_CHECKING

import pytest

from modulesKIT.modules.helpers.generic_config import AppConfig
from modulesKIT.modules.tb1.pact_roll import MAX_PULLS, PactRoller

if TYPE_CHECKING:
    import pathlib

FRACTIONAL_RATES = {"B": 45.5, "A": 45.5, "S": 4.5, "SS": 4.5}
ROLLS = 1000


def make_roller(
    tmp_path: "pathlib.Path", rates: dict[str, float], z_units: list[str]
) -> PactRoller:
    """Build a roller over a small pact file.

    Args:
        tmp_path: Where to write the data directory.
        rates: Rates of the `B` floor.
        z_units: Units of the `Z` rarity.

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
            "Pact of Fellowship": {},
        },
    }
    _ = (data / "pact.json").write_text(json.dumps(pact), encoding="utf-8")
    config = AppConfig.model_validate(
        {
            "directories": {"data_directory": str(tmp_path / "data")},
            "modules": {"tb1": {"port": 8002}},
            "version": "test",
        }
    )
    return PactRoller("tb1", config)


def test_fractional_rates_are_honoured(tmp_path: "pathlib.Path") -> None:
    """4.5% rates give 4.5% (an integer draw used to give 5% and 4%)."""
    roller = make_roller(tmp_path, FRACTIONAL_RATES, z_units=[])
    random.seed(1234)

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
