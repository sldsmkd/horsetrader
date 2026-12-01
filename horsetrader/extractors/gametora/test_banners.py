from datetime import datetime

from lxml import html

from horsetrader.core import JST

from .banners import parse_period, parse_pickups

# Trimmed from Gametora's redesigned gacha history page (2026-12): no type
# label, pickup identity only in the row thumbnail, Start/End as rendered
# datetimes in the pinned (UTC) Chrome timezone.
_NODE = """
<div id="30151">
  <img src="/images/umamusume/gacha/img_bnr_gacha_30151.png">
  <ul>
    <li><span><img src="/images/umamusume/supports/support_card_s_30134.png">
      <img src="/images/umamusume/icons/utx_ico_obtain_04.png">
      <span class="dotted-hover">Mejiro Ramonu</span> <span>New, 0.75%</span></span></li>
    <li><span><img src="/images/umamusume/characters/thumb/chara_stand_1066_106601.png">
      <span class="dotted-hover">Twin Turbo</span> <span>Rerun, 10%</span></span></li>
  </ul>
  <dl>
    <div><dt>Start</dt><dd><span><span>10 Sept 2021</span> <span><span>3:00</span></span></span></dd></div>
    <div><dt>End</dt><dd><span><span>20 Sept 2021</span> <span><span>2:59</span></span></span></dd></div>
  </dl>
</div>
"""


def test_pickups_carry_kind_and_master_id_from_thumbnail():
    pickups = parse_pickups(html.fromstring(_NODE))

    assert [(p["kind"], p["id"], p["is_new"], p["rate"]) for p in pickups] == [
        ("support", 30134, True, 0.0075),
        ("trainee", 106601, False, 0.1),
    ]


def test_period_reads_rendered_utc_datetimes_as_jst():
    period = parse_period(html.fromstring(_NODE))

    assert period.start == datetime(2021, 9, 10, 12, 0, tzinfo=JST)
    assert period.start + period.span == datetime(2021, 9, 20, 11, 59, tzinfo=JST)
