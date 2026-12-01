from dataclasses import dataclass, field
from math import isclose
from typing import Any

from ethicrawl import ResourceList
from msgspec import UNSET

from horsetrader.core import Config, Period, Periods, SingletonMeta, StableKey
from horsetrader.enums import Sources, SupportRarity
from horsetrader.extractors.gametora import Gametora
from horsetrader.extractors.gametora.banners import BANNER_INDEX_URL
from horsetrader.extractors.static import Static, store
from horsetrader.info import Logger
from horsetrader.models.config import load_gacha_config
from horsetrader.models.core import References
from horsetrader.models.entities import Support, Supports, Trainee, Trainees
from horsetrader.models.media import CurrenChan, Image, ImageRequest
from horsetrader.models.rewards import (
    Rewards,
    rewards_from_baked,
    stamp_first_original_rewards,
)
from horsetrader.output._records import SupportBannerRecord, TraineeBannerRecord
from horsetrader.semantics import daitaku

from .event import Event
from .events import Events

logger = Logger.get(__name__)

# Special Golden Week banners Gametora lists with no pickups — expected to be
# content-less, so they don't trip the "no resolvable contents" check.
_GOLDEN_WEEK_PICKUPLESS = {"banner-30434", "banner-30264"}


@daitaku
@dataclass
class Banner(Event):
    """A gacha banner event with a start/end date and a guest list.

    Banner is the abstract parent for the two concrete gacha kinds
    (`SupportBanner`, `TraineeBanner`). Identity is the class itself —
    isinstance dispatch replaces the old `BannerType` enum, and the
    serialisation discriminator is derived from the class name in the
    Eishin mapper layer.
    """

    contents: list[Trainee | Support] = field(default_factory=list, kw_only=True)
    rate_overrides: dict[str, float] = field(default_factory=dict, kw_only=True)
    art: Image | None = field(default=None, kw_only=True)

    def match(self, query: str) -> bool:
        return (
            super().match(query)
            or any(c.match(query) for c in self.contents)
        )

    def _banner_fields(self, period: Period) -> dict:
        # Shared record kwargs for both concrete banners; the runtime class
        # picks the record type (and thus the `type` tag) in `bake`. Bare
        # `Banner` is abstract — it has no record and isn't instantiated.
        return {
            **self._envelope(period),
            "contents": [c.key for c in self.contents],
            "image": f"/img/banners/{self.key}.webp",
            "rate_overrides": self.rate_overrides if self.rate_overrides else UNSET,
        }


@daitaku
@dataclass
class SupportBanner(Banner):
    """A support-card gacha banner."""

    def match(self, query: str) -> bool:
        return super().match(query)

    def bake(self, period: Period) -> SupportBannerRecord:
        return SupportBannerRecord(**self._banner_fields(period))


@daitaku
@dataclass
class TraineeBanner(Banner):
    """A trainee (character) gacha banner."""

    def match(self, query: str) -> bool:
        return super().match(query)

    def bake(self, period: Period) -> TraineeBannerRecord:
        return TraineeBannerRecord(**self._banner_fields(period))


_IdIndex = dict[tuple[str, int], Trainee | Support]


@daitaku
class Banners(Events[Banner], metaclass=SingletonMeta):
    SOURCES = (BANNER_INDEX_URL,)

    def __init__(self) -> None:
        self._trainee_count = 0
        self._support_count = 0
        self._trainee_empty_count = 0
        self._support_empty_count = 0
        super().__init__()

    def stats(self) -> dict[str, Any]:
        return {
            **super().stats(),
            "trainee": self._trainee_count,
            "support": self._support_count,
            "trainee_empty": self._trainee_empty_count,
            "support_empty": self._support_empty_count,
        }

    def search(self, query) -> list[Banner]:
        return super().search(query)

    def _validate_item(self, item: Banner) -> None:
        if not item.key:
            logger.warning("Banner missing key")
            return
        # Special Golden Week banners that genuinely list no pickups on Gametora —
        # whitelisted by id so the "no resolvable contents" check stays a real
        # data-quality signal for every other banner.
        pickupless_ok = str(item.key) in _GOLDEN_WEEK_PICKUPLESS
        if isinstance(item, TraineeBanner):
            self._trainee_count += 1
            if not item.contents and not pickupless_ok:
                self._trainee_empty_count += 1
                logger.warning(f"Trainee banner {item.key} has no resolvable contents")
        elif isinstance(item, SupportBanner):
            self._support_count += 1
            if not item.contents and not pickupless_ok:
                self._support_empty_count += 1
                logger.warning(f"Support banner {item.key} has no resolvable contents")

    def _enrichers(self):

        def _add_utc_period(banner: Banner) -> None:
            period = Static().banner_period(banner.key)
            if period is not None:
                banner.periods.append(period)
                banner.references.add(store.source())
            flags = Static().event_flags(str(banner.key))
            if flags:
                banner.apply_flags(flags)
                banner.references.add(store.source())

        return (_add_utc_period,)

    def _validate_collection(self) -> None:
        """Every curated reward block must land on a real banner (a key that
        matches no banner model is a typo or a stale id — fail loud)."""
        missing = {key for key in Static().banner_rewards() if key not in self}
        if missing:
            raise ValueError(
                f"curated rewards declared for banner(s) with no model: {sorted(missing)}"
            )
        missing = {key for key in Static().banner_contents() if key not in self}
        if missing:
            raise ValueError(
                f"curated EN contents declared for banner(s) with no model: {sorted(missing)}"
            )

    @staticmethod
    def _apply_curated_contents(banners: list[Banner]) -> None:
        """Replace a banner's JP pickups with its curated EN ``en.contents`` list.

        Global occasionally reshuffles JP banners (the 2nd Anniversary folded JP
        ``banner-30155`` into ``banner-30151``); Gametora stays JP-shaped, so
        the curated list wins wholesale. Each key must resolve to an entity of
        the banner's own kind — support banners take supports, trainee banners
        take trainees — or the pipeline fails loud (curated data). Rate
        overrides survive only for keys still on the banner; a card added here
        carries no override (its EN rate isn't published per-card).
        """
        curated = Static().banner_contents()
        if not curated:
            return
        by_key = {str(b.key): b for b in banners}
        for key, entity_keys in curated.items():
            banner = by_key.get(key)
            if banner is None:
                continue  # existence is the collection's check (_validate_collection)
            if isinstance(banner, SupportBanner):
                kind, lookup = "support", Supports()
            else:
                kind, lookup = "trainee", Trainees()
            contents: list[Trainee | Support] = []
            for entity_key in entity_keys:
                entity = lookup.get(entity_key)
                if entity is None:
                    raise ValueError(
                        f"{store.source()}: banner {key!r} en.contents entry "
                        f"{entity_key!r} is not a known {kind}"
                    )
                contents.append(entity)
            kept = {c.key for c in contents}
            banner.contents = contents
            banner.rate_overrides = {
                k: v for k, v in banner.rate_overrides.items() if k in kept
            }
            banner.references.add(store.source())

    @staticmethod
    def _stamp_curated_rewards(banners: list[Banner]) -> None:
        """Fold each banner's curated ``rewards`` block (e.g. ``{pulls: 4}``)
        onto the model, after the computed first-original carats. Parsing goes
        through the shared ``rewards_from_baked`` so the keys are validated like
        any other curated event's — runs in the primary build (not an enricher),
        so a malformed reward key fails the pipeline loud rather than warning."""
        curated = Static().banner_rewards()
        if not curated:
            return
        by_key = {b.key: b for b in banners}
        for key, raw in curated.items():
            banner = by_key.get(key)
            if banner is None:
                continue  # existence is the collection's check (_validate_collection)
            extra = rewards_from_baked(raw)
            if banner.rewards is None:
                banner.rewards = Rewards()
            banner.rewards.extend(extra)
            banner.references.add(store.source())

    _BANNER_CLASSES: dict[str, type[Banner]] = {
        "support": SupportBanner,
        "trainee": TraineeBanner,
    }

    def _fetch_primary(self) -> list[Banner]:
        records = list(Gametora().banners())
        images = self._process_images(records)
        by_id = self._build_id_index()

        banners: list[Banner] = []
        for record in records:
            banner_class = self._BANNER_CLASSES.get(record["banner_type"])
            if banner_class is None:
                logger.warning(
                    "Unknown banner kind %r for %s; skipping",
                    record.get("banner_type"), record.get("key"),
                )
                continue
            contents, rate_overrides = self._resolve_contents(record, by_id)
            art = images.get(record["image_url"])
            references = References(record.get("references", []))
            if art is not None:
                references.add(art.references)
            banners.append(
                banner_class(
                    key=StableKey(record["key"]),
                    periods=Periods([record["period"]]),
                    contents=contents,
                    rate_overrides=rate_overrides,
                    art=art,
                    correlations=dict(record.get("correlations", {})),
                    references=references,
                )
            )
        self._apply_curated_contents(banners)
        stamp_first_original_rewards(banners)
        self._stamp_curated_rewards(banners)
        return banners

    @staticmethod
    def _process_images(records: list[dict]) -> dict[str, Image | None]:
        outdir = Config().static / "img" / "banners"
        requests: ResourceList[ImageRequest] = ResourceList()
        for record in records:
            if image_url := record.get("image_url"):
                requests.append(
                    ImageRequest(
                        url=image_url,
                        outfile=outdir / f"{record['key']}.webp",
                    )
                )
        if not requests:
            return {}
        return CurrenChan().process(requests)

    @staticmethod
    def _resolve_contents(
        record: dict, by_id: _IdIndex
    ) -> tuple[list[Trainee | Support], dict[str, float]]:
        """Resolve each pickup to its entity by the Gametora master id.

        Gametora's pickup rows name the entity by id (read off the row
        thumbnail), so resolution is an exact lookup — no name, costume or
        rarity/type matching. A miss is a card or trainee we haven't ingested
        yet: warned and skipped.
        """
        contents: list[Trainee | Support] = []
        rate_overrides: dict[str, float] = {}
        for pickup in record.get("pickups", []):
            atom = by_id.get((pickup["kind"], pickup["id"]))
            if atom is None:
                logger.warning(
                    "No %s with gametora id %s for %s pickup %r",
                    pickup["kind"], pickup["id"], record["key"], pickup["name"],
                )
                continue
            contents.append(atom)
            if override := Banners._rate_override(pickup, atom):
                rate_overrides.update(override)
        return contents, dict(sorted(rate_overrides.items()))

    @staticmethod
    def _rate_override(pickup: dict, atom: Trainee | Support) -> dict[str, float]:
        """Return this pickup's rate when it differs from the standing default.

        Gametora stores the rate next to each pickup label, but the frontend
        consumes banner contents by stable key. The resolution point is
        therefore the safest place to carry the percentage across.
        """
        rate = pickup.get("rate")
        if rate is None:
            return {}
        tier = Banners._rarity_tier(atom)
        if tier is None:
            return {}
        config = load_gacha_config()
        defaults = config.effective_featured_rates()
        default_rate = defaults.get(tier)
        if default_rate is not None and isclose(rate, default_rate, abs_tol=1e-9):
            return {}
        return {str(atom.key): rate}

    @staticmethod
    def _rarity_tier(atom: Trainee | Support) -> str | None:
        if isinstance(atom, Support):
            if atom.rarity == SupportRarity.SSR:
                return "crystal"
            if atom.rarity == SupportRarity.SR:
                return "gold"
            if atom.rarity == SupportRarity.R:
                return "silver"
            return None
        if atom.variant.rarity == 3:
            return "crystal"
        if atom.variant.rarity == 2:
            return "gold"
        if atom.variant.rarity == 1:
            return "silver"
        return None

    @staticmethod
    def _build_id_index() -> _IdIndex:
        """Every trainee and support keyed by (kind, Gametora master id)."""
        index: _IdIndex = {}
        for kind, entities in (("trainee", Trainees()), ("support", Supports())):
            for entity in entities.values():
                gametora_id = entity.correlations.get(Sources.GAMETORA.value)
                if gametora_id is not None:
                    index[(kind, gametora_id)] = entity
        return index
