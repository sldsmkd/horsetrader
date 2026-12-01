import re
from typing import Sequence

from lxml import html

from horsetrader.core import JST, SingletonMeta, Period
from horsetrader.enums import CacheTime, Sources
from horsetrader.extractors.helpers import xpath_all, xpath_attr, xpath_first
from horsetrader.info import Logger
from horsetrader.semantics import transcend
from horsetrader.transport import UmaClient

from .dates import DL_LABELS_EN, rendered_dl_period

logger = Logger.get(__name__)


_GAMETORA_BASE_URL = "https://gametora.com"
BANNER_INDEX_URL = (
    "https://gametora.com/umamusume/gacha/history?server=ja&year=all&type=all"
)
_BANNER_MAIN_EXPR = "//main"
_BANNER_DIV_EXPR = (
    './/div[@id and .//img[contains(@src, "/images/umamusume/gacha/img_bnr_gacha_")]]'
)
_BANNER_IMG_EXPR = './/img[contains(@src, "/images/umamusume/gacha/img_bnr_gacha_")][1]'
_PICKUP_ROW_EXPR = ".//ul//li"
_PICKUP_THUMB_EXPR = ".//img/@src"

# Each pickup row's thumbnail names the entity outright — Gametora's
# 2026-12 redesign dropped the "Support Card Gacha" / "Character Gacha" label
# and the "(SSR Speed)" descriptor, but the thumbnail carries the master id:
# support card art is `support_card_s_{support_id}`, trainee art is
# `chara_stand_{chara_id}_{card_id}` (card_id = the trainee id).
_SUPPORT_THUMB_PATTERN = re.compile(r"/supports/support_card_s_(?P<id>\d+)\.png")
_TRAINEE_THUMB_PATTERN = re.compile(r"/characters/thumb/chara_stand_\d+_(?P<id>\d+)\.png")
_RATE_PATTERN = re.compile(r"(?P<rate>\d+(?:\.\d+)?)\s*%")

# Golden Week specials Gametora lists with no pickups at all, so the type
# can't be read off a pickup thumbnail. Typed from the pre-redesign page's
# "Character Gacha" label; the model whitelists them as content-less.
_PICKUPLESS_TYPES: dict[int, str] = {30264: "trainee", 30434: "trainee"}


def _parse_rate(raw: str) -> float | None:
    match = _RATE_PATTERN.search(raw)
    if match is None:
        return None
    return round(float(match.group("rate")) / 100, 8)


def parse_pickups(node: html.HtmlElement) -> list[dict]:
    """Extract pickup entries from a banner node.

    Returns dicts with ``kind`` (``"support"`` / ``"trainee"``), the entity
    master ``id`` read off the row thumbnail, the display ``name``, ``is_new``
    and ``rate``. A row whose thumbnail names neither kind is skipped.
    """
    pickups: list[dict] = []
    for row in xpath_all(node, _PICKUP_ROW_EXPR):
        kind = entity_id = None
        for src in row.xpath(_PICKUP_THUMB_EXPR):
            if m := _SUPPORT_THUMB_PATTERN.search(src):
                kind, entity_id = "support", int(m.group("id"))
                break
            if m := _TRAINEE_THUMB_PATTERN.search(src):
                kind, entity_id = "trainee", int(m.group("id"))
                break
        if kind is None:
            continue
        row_text = " ".join(row.text_content().split())
        pickups.append(
            {
                "kind": kind,
                "id": entity_id,
                "name": row_text,
                "is_new": bool(re.search(r"\bnew\b", row_text, re.IGNORECASE)),
                "rate": _parse_rate(row_text),
            }
        )
    return pickups


def parse_period(node: html.HtmlElement) -> Period:
    """The banner's JST `Period` from its rendered Start/End fields."""
    return rendered_dl_period(node, DL_LABELS_EN, JST)


@transcend
class GametoraBanners(metaclass=SingletonMeta):
    """Scraper for the JP gacha banner history index on Gametora."""

    def __init__(self):
        self._uc = UmaClient()

    def banners(self) -> Sequence[dict]:
        tree = html.fromstring(
            self._uc.get(BANNER_INDEX_URL, chrome=True, cache=CacheTime.INDEX)
        )

        main = xpath_first(tree, _BANNER_MAIN_EXPR)
        if main is None:
            raise ValueError("Gametora banners: main block not found")

        nodes = xpath_all(main, _BANNER_DIV_EXPR)
        if not nodes:
            raise ValueError("Gametora banners: no banner nodes found")

        records: list[dict] = []
        for node in nodes:
            raw_id = node.get("id", "").strip()
            if not raw_id.isdigit():
                continue
            banner_id = int(raw_id)

            pickups = parse_pickups(node)
            kinds = {p["kind"] for p in pickups}
            if len(kinds) == 1:
                banner_type = kinds.pop()
            elif not kinds and banner_id in _PICKUPLESS_TYPES:
                banner_type = _PICKUPLESS_TYPES[banner_id]
            else:
                logger.warning(
                    "Skipping banner %s: cannot type from pickups %s",
                    banner_id, sorted(kinds) or "(none)",
                )
                continue

            try:
                period = parse_period(node)
            except ValueError as exc:
                logger.warning("Skipping banner %s: %s", banner_id, exc)
                continue

            image_path = xpath_attr(node, _BANNER_IMG_EXPR, "src")
            if not image_path:
                logger.warning("Skipping banner %s: missing image path", banner_id)
                continue
            image_url = (
                image_path
                if image_path.startswith("http")
                else f"{_GAMETORA_BASE_URL}{image_path}"
            )

            records.append(
                {
                    "key": f"banner-{banner_id}",
                    "banner_id": banner_id,
                    "period": period,
                    "banner_type": banner_type,
                    "image_url": image_url,
                    "pickups": pickups,
                    "correlations": {Sources.GAMETORA.value: banner_id},
                    "references": [BANNER_INDEX_URL],
                }
            )

        logger.info("Extracted %s banners from Gametora", len(records))
        return records
