from datetime import datetime

from horsetrader.core import UTC, StableKey
from horsetrader.models.rewards import rewards_to_baked

from .anniversary_mission import _celebration_rewards, _confirmed_en_period


def test_part_two_login_keeps_card_days_carats_and_present_separate():
    rewards = _celebration_rewards(StableKey("mission-00218"))

    assert rewards_to_baked(rewards) == {
        "free_carats": 3000,
        "sequence": {
            "type": "free_carats",
            "sequence": [300] * 10,
        },
    }


def test_announced_parts_carry_their_curated_start():
    part_one = _confirmed_en_period(StableKey("mission-00301"))
    part_two = _confirmed_en_period(StableKey("mission-00302"))

    assert part_one is not None and part_one.start == datetime(2026, 11, 21, 22, tzinfo=UTC)
    assert part_two is not None and part_two.start == datetime(2026, 12, 1, 22, tzinfo=UTC)


def test_unannounced_part_has_no_curated_start():
    # 2.5th Anniversary Part 2 — not on any Global schedule yet.
    assert _confirmed_en_period(StableKey("mission-00373")) is None
