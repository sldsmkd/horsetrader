import re
from datetime import datetime
from zoneinfo import ZoneInfo

from horsetrader.core import JST, Period
from horsetrader.transport import CHROME_TIMEZONE

# Gametora renders dates as English prose ("1 Jan 2021 – 15 Jan 2021") rather
# than a machine-readable format. These helpers centralise the parsing so every
# banner/event extractor can import them instead of duplicating the month dict.
#
# Two kinds of Gametora date, which must not be confused:
#
# - **Static calendar dates** (banner pages, release dates) are plain strings in
#   the HTML. `parse_date` stamps them as the JP-server content-drop instant:
#   12:00 JST on the listed calendar day (= reset 00:00 JST + 12h drop interval).
# - **Rendered datetimes** (missions, Champions Meeting, Legend Races, story
#   events) are formatted client-side from an instant, in the *browser's*
#   timezone — never JST/UTC by page locale. `UmaClient` pins Chrome to
#   `CHROME_TIMEZONE`, and `rendered_instant` is the one place that reads a
#   rendered wall-clock back into an aware instant.

_MONTHS: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_DATE_RANGE_PATTERN = re.compile(
    r"(?P<start>\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})"
    r"\s*[–\-]\s*"
    r"(?P<end>\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})"
)


def parse_date(value: str) -> datetime:
    """Parse a Gametora prose date like "1 Jan 2021" into the JST content-drop instant."""
    parts = value.strip().split()
    if len(parts) != 3:
        raise ValueError(f"Cannot parse Gametora date: {value!r}")
    day = int(parts[0])
    month = _MONTHS.get(parts[1].lower().rstrip("."))
    if month is None:
        raise ValueError(f"Unknown month token in Gametora date: {parts[1]!r}")
    return datetime(
        year=int(parts[2]),
        month=month,
        day=day,
        hour=12,
        tzinfo=JST,
    )


def rendered_instant(wall_clock: datetime) -> datetime:
    """The aware instant behind a naive wall-clock Gametora rendered in Chrome.

    Callers convert to the zone their model wants (JST for the JP substrate,
    UTC for the EN overlay) with `.astimezone()` — never `.replace(tzinfo=…)`,
    which would relabel the browser's wall-clock as a different zone.
    """
    if wall_clock.tzinfo is not None:
        raise ValueError("rendered wall-clock must be naive")
    return wall_clock.replace(tzinfo=ZoneInfo(CHROME_TIMEZONE))


def parse_period(raw_text: str) -> Period:
    """Extract a Period from a Gametora text block containing a date range."""
    collapsed = " ".join(raw_text.replace("\xa0", " ").split())
    match = _DATE_RANGE_PATTERN.search(collapsed)
    if match is None:
        raise ValueError(f"Cannot parse Gametora date range: {collapsed!r}")
    start = parse_date(match.group("start"))
    end = parse_date(match.group("end"))
    return Period(start=start, span=end - start)


# Gametora's 2026-12 redesign renders event windows as a definition list —
# `<dl><div><dt>Start</dt><dd>24 Feb 2023 3:00</dd></div>…</dl>` (EN) or
# `<dt>開始</dt><dd>2023年12月22日 20:00</dd>` (JA) — formatted client-side, so
# the values are rendered wall-clocks in the pinned Chrome timezone.
_DL_FIELD_EXPR = './/dl//div[dt[normalize-space(text())="{label}"]]/dd'
_EN_RENDERED_PATTERN = re.compile(
    r"^(?P<day>\d{1,2}) (?P<month>[A-Za-z]{3,9})\.? (?P<year>\d{4}),? "
    r"(?P<hour>\d{1,2}):(?P<minute>\d{2})$"
)
_JA_RENDERED_PATTERN = re.compile(
    r"^(?P<year>\d{4})年(?P<month>\d{1,2})月(?P<day>\d{1,2})日 "
    r"(?P<hour>\d{1,2}):(?P<minute>\d{2})$"
)
DL_LABELS_EN = ("Start", "End")
DL_LABELS_JA = ("開始", "終了")


def _parse_rendered_wall_clock(text: str) -> datetime:
    if m := _JA_RENDERED_PATTERN.match(text):
        month = int(m.group("month"))
    elif m := _EN_RENDERED_PATTERN.match(text):
        month = _MONTHS.get(m.group("month").lower())
        if month is None:
            raise ValueError(f"Unknown month token in Gametora datetime: {text!r}")
    else:
        raise ValueError(f"Cannot parse Gametora rendered datetime: {text!r}")
    return datetime(
        int(m.group("year")), month, int(m.group("day")),
        int(m.group("hour")), int(m.group("minute")),
    )


def rendered_dl_period(node, labels: tuple[str, str], zone) -> Period:
    """The `Period` from a node's rendered Start/End definition list, in `zone`.

    `labels` is the (start, end) `<dt>` text — `DL_LABELS_EN` or
    `DL_LABELS_JA`. Raises ValueError when a field is missing, unparseable, or
    the end isn't after the start.
    """
    instants: list[datetime] = []
    for label in labels:
        fields = node.xpath(_DL_FIELD_EXPR.format(label=label))
        if not fields:
            raise ValueError(f"missing {label} field")
        text = " ".join(fields[0].text_content().replace("\xa0", " ").split())
        instants.append(rendered_instant(_parse_rendered_wall_clock(text)).astimezone(zone))
    start, end = instants
    if end <= start:
        raise ValueError(f"end {end} is not after start {start}")
    return Period(start=start, span=end - start)
