from types import SimpleNamespace
from unittest.mock import patch

from horsetrader.core import Periods, StableKey

from .banner import Banners, TraineeBanner


def test_documented_jp_only_banner_is_not_predictable():
    banner = TraineeBanner(key=StableKey("banner-30130"), periods=Periods())
    static = SimpleNamespace(
        banner_period=lambda key: None,
        event_flags=lambda key: {"predictable": False},
    )

    with patch("horsetrader.models.events.banner.Static", return_value=static):
        enricher = next(iter(Banners._enrichers(None)))
        enricher(banner)

    assert not banner.predictable


def test_pickups_resolve_by_gametora_id():
    pocket = SimpleNamespace(key="support-20056-jungle-pocket")
    turbo = SimpleNamespace(key="trainee-106601-twin-turbo")
    by_id = {("support", 20056): pocket, ("trainee", 106601): turbo}
    record = {
        "key": "banner-30151",
        "pickups": [
            {"kind": "support", "id": 20056, "name": "Jungle Pocket New, 0.75%", "rate": None},
            {"kind": "support", "id": 99999, "name": "Not Ingested New", "rate": None},
        ],
    }

    contents, rates = Banners._resolve_contents(record, by_id)

    assert contents == [pocket]
    assert rates == {}
