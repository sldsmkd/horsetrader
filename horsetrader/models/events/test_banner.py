from types import SimpleNamespace
from unittest.mock import patch

from horsetrader.core import Periods, StableKey

from . import banner as banner_module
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


def test_curated_en_contents_replace_jp_pickups():
    """Global folded JP banner-30155 into banner-30151: the curated list wins
    wholesale, kept cards keep their JP rate, added cards carry none."""
    from .banner import SupportBanner

    ramonu = SimpleNamespace(key="support-30134-mejiro-ramonu")
    pocket = SimpleNamespace(key="support-20056-jungle-pocket")
    akebono = SimpleNamespace(key="support-20060-hishi-akebono")
    progenitors = SimpleNamespace(key="support-30137-ancestors-guides")
    by_key = {s.key: s for s in (ramonu, pocket, akebono, progenitors)}

    banner = SupportBanner(
        key=StableKey("banner-30151"),
        periods=Periods(),
        contents=[pocket, ramonu],
        rate_overrides={"support-20056-jungle-pocket": 0.0075, "support-99999-gone": 0.01},
    )
    static = SimpleNamespace(
        banner_contents=lambda: {
            "banner-30151": [
                "support-30137-ancestors-guides",
                "support-30134-mejiro-ramonu",
                "support-20056-jungle-pocket",
                "support-20060-hishi-akebono",
            ]
        }
    )
    supports = SimpleNamespace(get=by_key.get)

    with (
        patch.object(banner_module, "Static", return_value=static),
        patch.object(banner_module, "Supports", return_value=supports),
    ):
        Banners._apply_curated_contents([banner])

    assert [c.key for c in banner.contents] == [
        "support-30137-ancestors-guides",
        "support-30134-mejiro-ramonu",
        "support-20056-jungle-pocket",
        "support-20060-hishi-akebono",
    ]
    assert banner.rate_overrides == {"support-20056-jungle-pocket": 0.0075}


def test_curated_en_contents_unknown_key_fails_loud():
    import pytest

    from .banner import SupportBanner

    banner = SupportBanner(key=StableKey("banner-30151"), periods=Periods())
    static = SimpleNamespace(banner_contents=lambda: {"banner-30151": ["support-00000-typo"]})
    supports = SimpleNamespace(get=lambda key: None)

    with (
        patch.object(banner_module, "Static", return_value=static),
        patch.object(banner_module, "Supports", return_value=supports),
        pytest.raises(ValueError, match="support-00000-typo"),
    ):
        Banners._apply_curated_contents([banner])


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
