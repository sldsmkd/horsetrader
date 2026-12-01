"""Chrome-rendered Gametora datetimes are UTC wall-clocks (Chrome is pinned to
`CHROME_TIMEZONE`), never JST/UTC by page locale. Fixture strings are real
renders from a UTC-pinned browser."""

from datetime import datetime, timedelta

import pytest
from lxml import html

from horsetrader.core import JST, UTC

from .champions_meetings import GametoraChampionsMeetings
from .dates import DL_LABELS_EN, rendered_dl_period, rendered_instant
from .legend_races import GametoraLegendRaces
from .missions import GametoraMissions
from .story import GametoraStory


def test_rendered_instant_reads_pinned_wall_clock():
    assert rendered_instant(datetime(2026, 11, 8, 20, 0)) == datetime(2026, 11, 8, 20, 0, tzinfo=UTC)


def test_rendered_instant_rejects_aware_input():
    with pytest.raises(ValueError, match="naive"):
        rendered_instant(datetime(2026, 11, 8, 20, 0, tzinfo=JST))


def _dl_block(start_label: str, start: str, end_label: str, end: str):
    return html.fromstring(
        f"<div><dl><div><dt>{start_label}</dt><dd><span><span>{start}</span></span></dd></div>"
        f"<div><dt>{end_label}</dt><dd>{end}</dd></div></dl></div>"
    )


def test_jp_mission_window_crosses_into_next_jst_day():
    block = _dl_block("開始", "2026年11月8日 20:00", "終了", "2026年11月15日 19:59")
    period = GametoraMissions._parse_period(block, en=False)
    assert period is not None
    assert period.start == datetime(2026, 11, 9, 5, 0, tzinfo=JST)
    assert period.start.utcoffset() == timedelta(hours=9)
    assert period.start + period.span == datetime(2026, 11, 16, 4, 59, tzinfo=JST)


def test_en_mission_window_is_global_reset():
    block = _dl_block("Start", "5 Nov 2026 15:00", "End", "12 Nov 2026 14:59")
    period = GametoraMissions._parse_period(block, en=True)
    assert period is not None
    assert period.start == datetime(2026, 11, 5, 15, 0, tzinfo=UTC)
    assert period.start.utcoffset() == timedelta(0)


def test_rendered_dl_reads_gametora_sept():
    block = _dl_block("Start", "10 Sept 2021 3:00", "End", "20 Sept 2021 2:59")
    period = rendered_dl_period(block, DL_LABELS_EN, JST)
    assert period.start == datetime(2021, 9, 10, 12, 0, tzinfo=JST)


def test_legend_race_window_is_jp_noon_drop():
    period = GametoraLegendRaces._parse_period("2026年11月6日 3:00 – 2026年11月11日 19:59")
    assert period.start == datetime(2026, 11, 6, 12, 0, tzinfo=JST)


def test_story_window_is_jp_noon_drop():
    period = GametoraStory._parse_period("2022年3月29日 3:00 から 2022年4月6日 2:59")
    assert period.start == datetime(2022, 3, 29, 12, 0, tzinfo=JST)


def test_cm_legacy_explicit_time_is_rendered():
    period = GametoraChampionsMeetings._parse_jp_period("2021年5月14日 3:00 – 2021年5月20日 2:59")
    assert period.start == datetime(2021, 5, 14, 12, 0, tzinfo=JST)


def test_cm_date_only_row_stamps_jp_boundary():
    period = GametoraChampionsMeetings._parse_jp_period("日本版 2026年10月20日 2026年10月26日")
    assert period.start == datetime(2026, 10, 20, 12, 0, tzinfo=JST)
