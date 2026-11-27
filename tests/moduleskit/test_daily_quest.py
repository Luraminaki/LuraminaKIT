"""TB1's 41-day daily quest rotation and its forecast (UTC days)."""

from datetime import UTC, date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, ClassVar, final, override

import pytest

from modulesKIT.modules.tb1 import daily_quest
from modulesKIT.modules.tb1.daily_quest import (
    DAILY_QUEST_NAMES,
    DAILY_ROTATION,
    ROTATION_LENGTH,
    DailyQuestSchedule,
)

if TYPE_CHECKING:
    from datetime import tzinfo

    from fastapi.testclient import TestClient

SCHEDULE = DailyQuestSchedule()
EASTERN = timezone(timedelta(hours=-5))


@final
class FrozenDatetime(datetime):
    """`datetime` whose `now` is a fixed instant.

    Attributes:
        instant: What `now` answers (timezone-aware).
    """

    instant: ClassVar[datetime] = datetime(2026, 11, 27, 12, tzinfo=UTC)

    @classmethod
    @override
    def now(cls, tz: "tzinfo | None" = None) -> "FrozenDatetime":
        """Read the frozen clock.

        Args:
            tz: Timezone to express the instant in.

        Returns:
            The instant.
        """
        moment = cls.instant.astimezone(tz)
        return cls.fromtimestamp(moment.timestamp(), moment.tzinfo)


def freeze(monkeypatch: pytest.MonkeyPatch, instant: datetime) -> None:
    """Stop the forecast's clock at `instant`.

    Args:
        monkeypatch: Restores the real clock afterwards.
        instant: Timezone-aware time to freeze at.
    """
    monkeypatch.setattr(FrozenDatetime, "instant", instant)
    monkeypatch.setattr(daily_quest, "datetime", FrozenDatetime)


def test_rotation_table_is_complete() -> None:
    """One entry per rotation day, every quest id named."""
    assert len(DAILY_ROTATION) == ROTATION_LENGTH
    assert {quest for day in DAILY_ROTATION for quest in day} - set(DAILY_QUEST_NAMES) == set()


def test_epoch_is_day_zero() -> None:
    """2015-01-01 is the first rotation day (golden value of the game's own table)."""
    assert SCHEDULE.quests_for(date(2015, 1, 1)) == (
        "Particle Hoarder Horde?",
        "Metal Runner Rampage",
    )


def test_rotation_wraps_every_41_days() -> None:
    """A date and the date 41 days later share their quests."""
    day = date(2026, 11, 27)

    assert SCHEDULE.quests_for(day) == SCHEDULE.quests_for(day + timedelta(days=ROTATION_LENGTH))
    assert SCHEDULE.quests_for(day) != SCHEDULE.quests_for(day + timedelta(days=1))


def test_dates_before_the_epoch_wrap_backwards() -> None:
    """The day before the epoch is the last rotation day, not a negative index."""
    assert SCHEDULE.rotation_day_index(date(2014, 12, 31)) == ROTATION_LENGTH - 1


@pytest.mark.parametrize(
    ("instant", "today"),
    [
        (datetime(2026, 11, 27, 23, 59, 59, tzinfo=UTC), date(2026, 11, 27)),
        (datetime(2026, 11, 28, 0, 0, 0, tzinfo=UTC), date(2026, 11, 28)),
        # 20:00 in UTC-5 is already the next day in UTC.
        (datetime(2026, 11, 27, 20, 0, 0, tzinfo=EASTERN), date(2026, 11, 28)),
    ],
)
def test_forecast_day_is_the_utc_day(
    monkeypatch: pytest.MonkeyPatch, instant: datetime, today: date
) -> None:
    """The forecast's first day turns at midnight UTC, whatever the host's timezone."""
    freeze(monkeypatch, instant)

    entry = SCHEDULE.forecast(1)[0]  # one day asked: one entry

    assert (entry.label, entry.quest_1, entry.quest_2) == ("Today", *SCHEDULE.quests_for(today))


@pytest.mark.parametrize(
    ("start", "labels"),
    [
        (date(2026, 11, 27), ["Today", "Tomorrow", "2026-11-29"]),
        (date(2028, 2, 27), ["Today", "Tomorrow", "2028-02-29", "2028-03-01"]),
        (date(2026, 12, 31), ["Today", "Tomorrow", "2027-01-02"]),
    ],
)
def test_forecast_labels(monkeypatch: pytest.MonkeyPatch, start: date, labels: list[str]) -> None:
    """Today, Tomorrow, then ISO dates, across leap days and year ends."""
    freeze(monkeypatch, datetime(start.year, start.month, start.day, 12, tzinfo=UTC))

    assert [entry.label for entry in SCHEDULE.forecast(len(labels))] == labels


@pytest.mark.parametrize("days", [1, 7])
def test_forecast_day_bounds_are_accepted(days: int) -> None:
    """1 and 7 days are both valid lengths."""
    assert len(SCHEDULE.forecast(days)) == days


@pytest.mark.parametrize("days", [0, 8])
def test_forecast_out_of_bounds_is_refused(days: int) -> None:
    """0 and 8 days are refused with the user-facing message."""
    with pytest.raises(ValueError, match=f"days must be between 1 and 7, got {days}"):
        _ = SCHEDULE.forecast(days)


def test_dq_route_forecasts_three_days_by_default(
    tb1: "TestClient", monkeypatch: pytest.MonkeyPatch
) -> None:
    """`!tb1.dq` alone gives the header and three days."""
    freeze(monkeypatch, datetime(2015, 1, 1, 12, tzinfo=UTC))

    response = tb1.get("/api/tb1/daily_quest").json()

    assert response["status"] == "SUCCESS"
    assert response["data"].splitlines() == [
        "**TB1 Daily Quest Forecast (UTC)**",
        "**Today**: Particle Hoarder Horde? / Metal Runner Rampage",
        "**Tomorrow**: Rarity Rumble / Hedgehog Hullabaloo",
        "**2015-01-03**: Yamamoto's Puzzle Quest II / Sweet Temptation",
    ]
