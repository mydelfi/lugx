"""Refresh the mydelfi game catalog from Steam, Epic Games and GOG deals (USD).

Run manually:
    python refresh_catalog.py

Or schedule it daily (GitHub Actions / PythonAnywhere) so prices and deals stay current.

What it does:
  * refreshes price / discount / offer end date of every Steam game in data/seed-games.json
  * removes games whose discount has ended
  * scans current Steam specials and adds popular discounted games not in the catalog yet
  * looks up every catalog game on Epic Games (GraphQL, USD prices) and attaches the
    Epic offer (price, discount, offer end date, store link) when it exists
  * scans Epic on-sale base games and adds strong Epic-only deals as extra entries
  * scans the GOG discounted catalog (USD), attaches the GOG offer to matching games
    and adds popular GOG-only deals; GOG "free for a limited time" giveaways are
    added as 100% off offers with their end date
  * picks the cheapest offer per game (top-level price fields mirror the cheapest offer)
  * re-seeds the local SQLite database when the catalog changes

Custom games added from the admin panel live in data/custom-games.json and are not touched.
"""

import argparse
import gzip
import html
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
SEED_PATH = os.path.join(ROOT, "data", "seed-games.json")
CUSTOM_PATH = os.path.join(ROOT, "data", "custom-games.json")
IMG_DIR = os.path.join(ROOT, "images", "games")
LOG_PATH = os.path.join(ROOT, "data", "refresh.log")

REGION = "eg"
STORE = "https://store.steampowered.com"
EPIC_URL = "https://store.epicgames.com/graphql"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
AGE_COOKIES = (
    "birthtime=283993201; mature_content=1; wants_mature_content=1; "
    "lastagecheckage=1-January-1980; Steam_Language=english"
)
EPIC_HEADERS = {
    "User-Agent": UA,
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": "https://store.epicgames.com",
    "Referer": "https://store.epicgames.com/en-US/",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip",
}
DETAIL_FILTERS = (
    "basic,genres,categories,price_overview,recommendations,metacritic,"
    "release_date,developers,publishers,platforms,short_description"
)

MAX_GAMES = 200
SCAN_PAGES = 8
MIN_REVIEWS = 100

EPIC_EXTRA = 80
EPIC_SCAN_PAGES = 16
EPIC_MIN_ORIGINAL = 19.99
EPIC_MIN_DISCOUNT = 30

GOG_EXTRA = 60
GOG_MIN_ORIGINAL = 9.99
GOG_MIN_DISCOUNT = 50
GOG_MIN_REVIEWS = 100
GOG_HOME_URL = "https://www.gog.com/en/"
GOG_SECTIONS_URL = "https://sections.gog.com/"
GOG_CATALOG_URL = (
    "https://catalog.gog.com/v1/catalog?countryCode=US&locale=en-US&currencyCode=USD"
    "&productType=in:game&discounted=true&limit=100&order=desc:discount&page={page}"
)
GOG_PRODUCT_URL = "https://api.gog.com/products/{id}?expand=description"
GOG_GENRE_MAP = {
    "role-playing": "RPG",
    "rpg": "RPG",
    "racing": "Racing",
    "sports": "Sports",
    "strategy": "Strategy",
    "simulation": "Simulation",
    "adventure": "Adventure",
    "action": "Action",
    "casual": "Casual",
    "indie": "Indie",
}

EPIC_FIELDS = """
        id title description offerType productSlug urlSlug releaseDate
        offerMappings { pageSlug pageType }
        seller { name }
        keyImages { type url width height }
        promotions { promotionalOffers { promotionalOffers { startDate endDate } } }
        price(country: $country) { totalPrice { discountPrice originalPrice currencyCode } }
"""

EPIC_KEYWORD_QUERY = """
query SearchStore($country: String!, $keywords: String, $count: Int) {
  Catalog {
    searchStore(country: $country, locale: "en-US", count: $count, keywords: $keywords) {
      elements { %s }
    }
  }
}
""" % EPIC_FIELDS

EPIC_BROWSE_QUERY = """
query SearchStore($country: String!, $start: Int, $count: Int) {
  Catalog {
    searchStore(country: $country, locale: "en-US", count: $count, start: $start, onSale: true, category: "games/edition/base") {
      paging { count total }
      elements { %s }
    }
  }
}
""" % EPIC_FIELDS

GENRE_PRIORITY = ["Racing", "Sports", "RPG", "Strategy", "Simulation", "Adventure", "Action", "Casual", "Indie"]
GENRE_OVERRIDES = {1245620: 'RPG', 1091500: 'RPG', 1086940: 'RPG', 1174180: 'Adventure', 4435490: 'Action', 3764200: 'Action', 252490: 'Action', 553850: 'Action', 2483190: 'Racing', 381210: 'Action', 1144200: 'Action', 4078430: 'Racing', 3321460: 'Adventure', 1149460: 'Simulation', 1172710: 'Adventure', 4356430: 'Sports', 1203620: 'Adventure', 3768760: 'Action', 2868840: 'Strategy', 4080220: 'Sports', 1771300: 'RPG', 1285190: 'RPG', 1903340: 'RPG', 1361210: 'Action'}
TAG_WHITELIST = {
    "Single-player", "Multi-player", "Co-op", "Online Co-op", "PvP",
    "Online PvP", "Cross-Platform Multiplayer", "Full controller support",
    "Steam Achievements",
}
EXCLUDE_APPIDS = {431960}  # Wallpaper Engine: a utility, not a game
FEATURED_PREF = [1245620, 1091500, 1086940, 1174180]
TOP_PREF = [4435490, 3764200, 252490, 553850, 2483190, 381210]

MONTHS = {
    name: index
    for index, name in enumerate(
        ["january", "february", "march", "april", "may", "june", "july",
         "august", "september", "october", "november", "december"],
        1,
    )
}


def log(msg):
    print(msg, flush=True)


def fetch(url, headers=None, retries=5, timeout=20, data=None):
    hdrs = {"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        hdrs.update(headers)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 429:
                time.sleep(8 + attempt * 8)
                continue
            if exc.code in (500, 502, 503, 504):
                time.sleep(2 + attempt * 3)
                continue
            raise
        except Exception as exc:
            last = exc
            time.sleep(1 + attempt * 2)
    raise last


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------

def clean_text(raw):
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def slugify(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    return slug or "game"


def norm_title(title):
    t = (title or "").lower()
    for ch in ("\u2122", "\u00ae", "\u00a9"):
        t = t.replace(ch, "")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    if t.endswith(" standard edition"):
        t = t[: -len(" standard edition")].strip()
    return t


# --------------------------------------------------------------------------
# Steam
# --------------------------------------------------------------------------

def fetch_details(appid):
    time.sleep(0.25)
    url = f"{STORE}/api/appdetails?appids={appid}&cc={REGION}&l=english&filters={DETAIL_FILTERS}"
    node = json.loads(fetch(url)).get(str(appid)) or {}
    if not node.get("success"):
        return "none", None
    return "ok", node.get("data")


def fetch_store_page(appid):
    try:
        time.sleep(0.25)
        raw = fetch(
            f"{STORE}/app/{appid}/?cc={REGION}&l=english",
            headers={"Cookie": AGE_COOKIES},
        )
        return raw.decode("utf-8", "replace")
    except Exception:
        return None


def parse_steam_end(page, now):
    """Read the 'Offer ends 4 January' line from a Steam store page.

    Steam does not expose an exact timestamp in the HTML, so the time of day is
    assumed to be 18:00 UTC (Steam sales normally rotate around 10:00 Pacific).
    """
    if not page:
        return None
    m = re.search(r'class="game_purchase_discount_countdown"[^>]*>(.*?)</p>', page, re.S)
    if not m:
        m = re.search(r'class="game_purchase_discount_countdown"[^>]*>(.*?)<', page, re.S)
    if not m:
        return None
    text = clean_text(m.group(1))
    match = re.search(r"Offer ends(?:\s+on)?\s+(\d{1,2})\s+([A-Za-z]+)", text)
    if match:
        day, month_name = int(match.group(1)), match.group(2)
    else:
        match = re.search(r"Offer ends(?:\s+on)?\s+([A-Za-z]+)\s+(\d{1,2})", text)
        if not match:
            return None
        month_name, day = match.group(1), int(match.group(2))
    month = MONTHS.get(month_name.lower())
    if not month:
        return None
    try:
        end = datetime(now.year, month, day, 18, 0, tzinfo=timezone.utc)
    except ValueError:
        return None
    if end < now - timedelta(days=1):
        try:
            end = end.replace(year=now.year + 1)
        except ValueError:
            return None
    return end


def steam_end_iso(page, now):
    end = parse_steam_end(page, now)
    return end.strftime("%Y-%m-%dT%H:%M:%SZ") if end else None


def search_deal_appids(pages):
    appids, seen = [], set()
    for page in range(pages):
        url = (
            f"{STORE}/search/results/?query&start={page * 100}&count=100"
            f"&specials=1&infinite=1&json=1&cc={REGION}&l=english&sort_by=_ASC"
        )
        try:
            data = json.loads(fetch(url))
        except Exception as exc:
            log(f"  search page {page + 1} failed: {exc}")
            continue
        for m in re.findall(r'data-ds-appid="([^"]+)"', data.get("results_html") or ""):
            if m.isdigit():
                appid = int(m)
                if appid not in seen:
                    seen.add(appid)
                    appids.append(appid)
        time.sleep(0.7)
    return appids


class DetailFetcher:
    """Fetches appdetails gently (one request at a time) so Steam does not throttle us."""

    def __init__(self, cache_path=""):
        self.cache_path = cache_path
        self.details = {}
        self.errors = set()
        if cache_path and os.path.exists(cache_path):
            try:
                with io.open(cache_path, encoding="utf-8") as fh:
                    self.details = {int(k): v for k, v in json.load(fh).items() if v}
            except Exception:
                self.details = {}

    def save_cache(self):
        if not self.cache_path:
            return
        try:
            with io.open(self.cache_path, "w", encoding="utf-8") as fh:
                json.dump({str(k): v for k, v in self.details.items()}, fh)
        except OSError:
            pass

    def ensure(self, appids):
        todo = [a for a in appids if a not in self.details and a not in self.errors]
        if not todo:
            return
        started = time.time()
        for index, appid in enumerate(todo, 1):
            try:
                status, data = fetch_details(appid)
            except Exception:
                self.errors.add(appid)
            else:
                if status == "ok" and data:
                    self.details[appid] = data
                elif status != "none":
                    self.errors.add(appid)
            if index % 25 == 0:
                log(f"  details {index}/{len(todo)} ({len(self.errors)} errors, {time.time() - started:.0f}s)")
                self.save_cache()
        self.save_cache()


def rec_total(data):
    return ((data or {}).get("recommendations") or {}).get("total") or 0


def is_discounted(data):
    if not data or data.get("type") != "game" or data.get("is_free"):
        return False
    if (data.get("release_date") or {}).get("coming_soon"):
        return False
    po = data.get("price_overview") or {}
    return (
        po.get("currency") == "USD"
        and po.get("discount_percent", 0) > 0
        and po.get("final", 0) > 0
        and po.get("initial", 0) > po.get("final", 0)
    )


def map_genre(data, appid):
    if appid in GENRE_OVERRIDES:
        return GENRE_OVERRIDES[appid]
    names = {g.get("description", "").lower() for g in data.get("genres") or []}
    for genre in GENRE_PRIORITY:
        if genre.lower() in names:
            return genre
    return "Action"


def build_tags(genre, data):
    tags = [genre]
    for cat in data.get("categories") or []:
        desc = cat.get("description") or ""
        if desc in TAG_WHITELIST and desc not in tags and len(tags) < 5:
            tags.append(desc)
    return ", ".join(tags)


def format_date(data):
    raw = (data.get("release_date") or {}).get("date") or ""
    for fmt in ("%d %b, %Y", "%b %d, %Y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%d %b %Y")
        except ValueError:
            pass
    return raw


def build_steam_entry(appid, data, slug, card_image, product_image, most_image):
    po = data["price_overview"]
    platforms = data.get("platforms") or {}
    plats = [name for key, name in (("windows", "Windows"), ("mac", "Mac"), ("linux", "Linux")) if platforms.get(key)]
    genre = map_genre(data, appid)
    return {
        "slug": slug,
        "steam_appid": appid,
        "title": data.get("name") or slug,
        "banner_title": data.get("name") or slug,
        "genre": genre,
        "price_old": round(po["initial"] / 100.0, 2),
        "price_new": round(po["final"] / 100.0, 2),
        "discount": int(po["discount_percent"]),
        "is_free": 0,
        "card_image": card_image,
        "most_image": most_image,
        "product_image": product_image,
        "description": clean_text(data.get("short_description")),
        "developer": ", ".join(data.get("developers") or []),
        "publisher": ", ".join(data.get("publishers") or []),
        "release_date": format_date(data),
        "platforms": ", ".join(plats),
        "rating": (data.get("metacritic") or {}).get("score"),
        "tags": build_tags(genre, data),
        "featured": 0,
        "top_played": 0,
        "sort": 0,
    }


def steam_offer(appid, price_old, price_new, discount, sale_end):
    return {
        "platform": "steam",
        "id": str(appid),
        "url": f"{STORE}/app/{appid}/",
        "price_old": price_old,
        "price_new": price_new,
        "discount": discount,
        "currency": "USD",
        "sale_end": sale_end,
    }


def download_steam_card(appid, dest, data, page=None):
    candidates = []
    if page:
        m = re.search(r'property="og:image"\s+content="([^"]+)"', page) or re.search(
            r'content="([^"]+)"\s+property="og:image"', page
        )
        if m:
            candidates.append(html.unescape(m.group(1)))
    if not candidates:
        time.sleep(0.25)
        try:
            page = fetch(
                f"{STORE}/app/{appid}/?cc={REGION}&l=english",
                headers={"Cookie": AGE_COOKIES},
            ).decode("utf-8", "replace")
            m = re.search(r'property="og:image"\s+content="([^"]+)"', page) or re.search(
                r'content="([^"]+)"\s+property="og:image"', page
            )
            if m:
                candidates.append(html.unescape(m.group(1)))
        except Exception:
            pass
    if data and data.get("header_image"):
        candidates.append(data["header_image"])
    for url in candidates:
        try:
            raw = fetch(url)
            if raw[:2] == b"\xff\xd8" and len(raw) > 8000:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as fh:
                    fh.write(raw)
                return True
        except Exception:
            continue
    return False


# --------------------------------------------------------------------------
# Epic Games
# --------------------------------------------------------------------------

def epic_query(query, variables, retries=4):
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    last = None
    for attempt in range(retries):
        time.sleep(0.35)
        try:
            raw = fetch(EPIC_URL, headers=EPIC_HEADERS, data=payload, timeout=30)
            data = json.loads(raw)
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (429, 500, 502, 503, 504):
                time.sleep(3 + attempt * 3)
                continue
            raise
        except Exception as exc:
            last = exc
            time.sleep(1 + attempt * 2)
            continue
        if data.get("errors"):
            message = str((data["errors"][0] or {}).get("message") or "Epic API error")[:220]
            raise RuntimeError(message)
        store = (data.get("data") or {}).get("Catalog", {}).get("searchStore") or {}
        return store
    raise RuntimeError(f"Epic API request failed: {last}")


def parse_iso_utc(raw):
    try:
        return datetime.strptime(str(raw)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def epic_offer(el, now):
    """Build our offer dict from an Epic catalog element, or None when unusable."""
    try:
        if el.get("offerType") != "BASE_GAME":
            return None
        total = ((el.get("price") or {}).get("totalPrice")) or {}
        if total.get("currencyCode") != "USD":
            return None
        disc, orig = total.get("discountPrice"), total.get("originalPrice")
        if not disc or not orig or disc <= 0 or orig <= 0:
            return None
        mappings = el.get("offerMappings") or []
        page_slug = (mappings[0].get("pageSlug") if mappings and mappings[0] else None) or el.get("productSlug") or ""
        if not page_slug:
            return None
        price_old = round(orig / 100.0, 2)
        price_new = round(disc / 100.0, 2)
        if disc >= orig:
            discount, sale_end = 0, None
        else:
            discount = int(round((1 - disc / orig) * 100))
            if discount <= 0:
                return None
            end = None
            for group in ((el.get("promotions") or {}).get("promotionalOffers") or []):
                for promo in (group.get("promotionalOffers") or []):
                    promo_end = parse_iso_utc(promo.get("endDate"))
                    if promo_end and promo_end > now and (end is None or promo_end > end):
                        end = promo_end
            sale_end = end.strftime("%Y-%m-%dT%H:%M:%SZ") if end else None
        return {
            "platform": "epic",
            "id": str(el.get("id") or page_slug),
            "url": f"https://store.epicgames.com/en-US/p/{page_slug}",
            "price_old": price_old,
            "price_new": price_new,
            "discount": discount,
            "currency": "USD",
            "sale_end": sale_end,
        }
    except Exception:
        return None


def find_epic_offer(title, now):
    """Search Epic by title and return the matching base-game offer (discounted or not)."""
    try:
        store = epic_query(
            EPIC_KEYWORD_QUERY,
            {"country": "EG", "keywords": title, "count": 10},
        )
    except Exception as exc:
        log(f"  epic lookup failed for {title!r}: {exc}")
        return None
    target = norm_title(title)
    if not target:
        return None
    offers = []
    for el in store.get("elements") or []:
        if el.get("offerType") != "BASE_GAME":
            continue
        if norm_title(el.get("title")) != target:
            continue
        offer = epic_offer(el, now)
        if offer:
            offers.append(offer)
    if not offers:
        return None
    offers.sort(key=lambda o: (0 if o["discount"] > 0 else 1, o["price_new"]))
    return offers[0]


def epic_extra_candidates(pages, now, exclude_norms, exclude_slugs):
    found = {}
    for page in range(pages):
        try:
            store = epic_query(EPIC_BROWSE_QUERY, {"country": "EG", "start": page * 100, "count": 100})
        except Exception as exc:
            log(f"  epic browse page {page + 1} failed: {exc}")
            continue
        for el in store.get("elements") or []:
            offer = epic_offer(el, now)
            if not offer or offer["discount"] < EPIC_MIN_DISCOUNT:
                continue
            if offer["price_old"] < EPIC_MIN_ORIGINAL or not offer["sale_end"]:
                continue
            title = clean_text(el.get("title"))
            key = norm_title(title)
            if not key or key in exclude_norms or key in found:
                continue
            if offer["url"].rsplit("/", 1)[-1] in exclude_slugs:
                continue
            desc = clean_text(el.get("description"))
            if len(desc) < 30:
                continue
            images = {img.get("type") for img in (el.get("keyImages") or [])}
            if "OfferImageWide" not in images:
                continue
            found[key] = (offer, el, desc)
    pool = sorted(
        found.values(),
        key=lambda c: (-c[0]["discount"], -c[0]["price_old"], c[1].get("title") or ""),
    )
    return pool


def image_ext(raw):
    if raw[:2] == b"\xff\xd8":
        return ".jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return None


def save_image(url, slug, suffix):
    if not url:
        return None
    try:
        time.sleep(0.25)
        raw = fetch(url, timeout=30)
    except Exception:
        return None
    ext = image_ext(raw)
    if not ext or len(raw) < 3000:
        return None
    rel = f"images/games/{slug}-{suffix}{ext}"
    dest = os.path.join(ROOT, rel.replace("/", os.sep))
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(raw)
    except OSError:
        return None
    return rel


def download_epic_images(slug, el):
    images = {}
    for img in el.get("keyImages") or []:
        if img.get("url") and img.get("type") not in images:
            images[img["type"]] = img["url"]
    wide = images.get("OfferImageWide") or images.get("OgImage") or images.get("Thumbnail")
    tall = images.get("OfferImageTall")
    card = save_image(wide, slug, "card")
    if not card:
        return None, None
    product = None
    if tall and tall != wide:
        product = save_image(tall, slug, "product")
    return card, product or card


def epic_genre(title, desc):
    text = f"{title} {desc}".lower()
    if any(k in text for k in ("racing", "race", "drift", "rally", "supercross", "motocross")):
        return "Racing"
    if any(k in text for k in ("football", "soccer", "basketball", "baseball", "hockey", "nba", "nfl", "ea sports")):
        return "Sports"
    if any(k in text for k in ("rpg", "role-playing", "dragon age", "mass effect", "elder scrolls")):
        return "RPG"
    if any(k in text for k in ("strategy", "total war", "civilization", "tactics", "commandos")):
        return "Strategy"
    if any(k in text for k in ("simulator", "simulation", "sims", "tycoon", "campus")):
        return "Simulation"
    if any(k in text for k in ("adventure", "journey", "mystery", "explorer")):
        return "Adventure"
    return "Action"


def epic_release_date(raw):
    try:
        return datetime.strptime(str(raw)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return ""


# --------------------------------------------------------------------------
# GOG
# --------------------------------------------------------------------------

def gog_offer(product):
    """Build our offer dict from a GOG catalog product, or None when it is not a USD deal."""
    price = product.get("price") or {}
    final_m = price.get("finalMoney") or {}
    base_m = price.get("baseMoney") or {}
    if final_m.get("currency") != "USD" or base_m.get("currency") != "USD":
        return None
    try:
        final = float(final_m.get("amount"))
        base = float(base_m.get("amount"))
    except (TypeError, ValueError):
        return None
    slug = product.get("slug") or ""
    pid = str(product.get("id") or "")
    if final < 0 or base <= final or not slug or not pid:
        return None
    discount = int(round((1 - final / base) * 100))
    if discount <= 0:
        return None
    return {
        "platform": "gog",
        "id": pid,
        "url": f"https://www.gog.com/en/game/{slug}",
        "price_old": round(base, 2),
        "price_new": round(final, 2),
        "discount": discount,
        "currency": "USD",
        "sale_end": None,
    }


def parse_gog_iso(raw):
    try:
        dt = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def gog_giveaway_offer(product, end):
    """Free-for-a-limited-time GOG giveaway: 100% off until the banner end date."""
    base_m = (product.get("price") or {}).get("baseMoney") or {}
    try:
        base = round(float(base_m.get("amount")), 2)
    except (TypeError, ValueError):
        base = 0
    slug = product.get("slug") or ""
    pid = str(product.get("id") or "")
    if not slug or not pid or not end:
        return None
    return {
        "platform": "gog",
        "id": pid,
        "url": f"https://www.gog.com/en/game/{slug}",
        "price_old": base if base > 0 else None,
        "price_new": 0,
        "discount": 100,
        "currency": "USD",
        "sale_end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def find_gog_giveaways(now):
    """Currently running GOG giveaways (free for a limited time) from the home page banner."""
    try:
        page = fetch(GOG_HOME_URL).decode("utf-8", "replace")
    except Exception as exc:
        log(f"  gog home page failed: {exc}")
        return []
    section_ids = []
    for m in re.finditer(r'"sectionType"\s*:\s*"GIVEAWAY_SECTION"', page):
        chunk = page[max(0, m.start() - 300):m.start()]
        found = re.findall(r'"sectionId"\s*:\s*"([0-9a-f-]{36})"', chunk)
        if found and found[-1] not in section_ids:
            section_ids.append(found[-1])
    giveaways = []
    for sid in section_ids:
        m = re.search(
            r'sections\.gog/(v1/pages/[0-9a-z]+/sections/' + re.escape(sid) + r'\?[^"\']*)',
            page,
        )
        if not m:
            continue
        path = re.sub(r"countryCode=[A-Z]{2}", "countryCode=US", m.group(1))
        try:
            time.sleep(0.3)
            data = json.loads(fetch(GOG_SECTIONS_URL + path, timeout=30))
        except Exception as exc:
            log(f"  gog giveaway section failed: {exc}")
            continue
        props = data.get("properties") or {}
        product = props.get("product") or {}
        end = parse_gog_iso(props.get("endDate"))
        if not product.get("slug") or not product.get("title") or not end or end <= now:
            continue
        offer = gog_giveaway_offer(product, end)
        if offer:
            giveaways.append({"title": clean_text(product.get("title")), "product": product, "offer": offer})
    return giveaways


def gog_discounted_pool(pages=0):
    """All (or the first `pages`) GOG discounted base games in USD."""
    pool = []
    try:
        first = json.loads(fetch(GOG_CATALOG_URL.format(page=1), timeout=30))
    except Exception as exc:
        log(f"  gog catalog page 1 failed: {exc}")
        return pool
    pool.extend(first.get("products") or [])
    total_pages = int(first.get("pages") or 1)
    if pages > 0:
        total_pages = min(total_pages, pages)
    for page in range(2, total_pages + 1):
        try:
            time.sleep(0.25)
            data = json.loads(fetch(GOG_CATALOG_URL.format(page=page), timeout=30))
            pool.extend(data.get("products") or [])
        except Exception as exc:
            log(f"  gog catalog page {page} failed: {exc}")
    return pool


def shorten(text, limit=300):
    text = clean_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "..."


def gog_description(product):
    try:
        time.sleep(0.25)
        data = json.loads(fetch(GOG_PRODUCT_URL.format(id=product.get("id")), timeout=30))
        desc = data.get("description") or {}
        if isinstance(desc, dict):
            raw = desc.get("lead") or desc.get("full") or ""
        else:
            raw = str(desc or "")
        return shorten(raw, 300)
    except Exception:
        return ""


def gog_genre(product):
    names = {str(g.get("name") or "").strip().lower() for g in product.get("genres") or []}
    for genre in GENRE_PRIORITY:
        if genre.lower() in names:
            return genre
    for name in names:
        mapped = GOG_GENRE_MAP.get(name)
        if mapped:
            return mapped
    return "Action"


def gog_platforms(product):
    names = {"windows": "Windows", "osx": "Mac", "linux": "Linux"}
    oses = product.get("operatingSystems") or []
    plats = [names[key] for key in ("windows", "osx", "linux") if key in oses]
    return ", ".join(plats) or "Windows"


def gog_release_date(raw):
    try:
        return datetime.strptime(str(raw)[:10], "%Y.%m.%d").strftime("%d %b %Y")
    except Exception:
        return ""


def gog_tile(base_url, suffix):
    if not base_url:
        return None
    return re.sub(r"\.(?:png|jpe?g|webp)$", "", base_url, flags=re.I) + suffix


def download_gog_images(slug, product):
    horizontal = product.get("coverHorizontal")
    card = save_image(gog_tile(horizontal, "_product_tile_extended_432x243_2x.jpg"), slug, "card")
    if not card:
        card = save_image(gog_tile(horizontal, "_product_tile_extended_432x243.jpg"), slug, "card")
    if not card:
        return None, None
    product_rel = save_image(product.get("coverVertical"), slug, "product")
    return card, product_rel or card


def build_gog_entry(slug, product, description, card_rel, product_rel, offer):
    title = clean_text(product.get("title"))
    genre = gog_genre(product)
    devs = [clean_text(d) for d in (product.get("developers") or []) if clean_text(d)]
    pubs = [clean_text(p) for p in (product.get("publishers") or []) if clean_text(p)]
    entry = {
        "slug": slug,
        "steam_appid": None,
        "title": title,
        "banner_title": title,
        "genre": genre,
        "is_free": 0,
        "card_image": card_rel,
        "most_image": None,
        "product_image": product_rel,
        "description": description,
        "developer": ", ".join(devs) or "GOG.com",
        "publisher": ", ".join(pubs) or ", ".join(devs) or "GOG.com",
        "release_date": gog_release_date(product.get("releaseDate") or product.get("storeReleaseDate")),
        "platforms": gog_platforms(product),
        "rating": None,
        "tags": f"{genre}, GOG",
        "featured": 0,
        "top_played": 0,
        "sort": 0,
    }
    apply_offers(entry, [offer])
    return entry


# --------------------------------------------------------------------------
# offers
# --------------------------------------------------------------------------

def apply_offers(entry, offers):
    """Mirror the cheapest offer into the top-level price fields."""
    chosen = min(
        offers,
        key=lambda o: (o["price_new"], 0 if o["platform"] == "steam" else 1),
    )
    entry["price_old"] = chosen["price_old"]
    entry["price_new"] = chosen["price_new"]
    entry["discount"] = chosen["discount"]
    entry["sale_end"] = chosen["sale_end"]
    entry["cheapest_platform"] = chosen["platform"]
    entry["offers"] = offers
    return entry


def load_custom_entries():
    if not os.path.exists(CUSTOM_PATH):
        return []
    try:
        with io.open(CUSTOM_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except Exception:
        return []


# --------------------------------------------------------------------------
# main refresh
# --------------------------------------------------------------------------

def run(
    max_games,
    pages,
    min_reviews,
    cache_path="",
    epic_extra=EPIC_EXTRA,
    epic_pages=EPIC_SCAN_PAGES,
    use_epic=True,
    gog_extra=GOG_EXTRA,
    use_gog=True,
):
    now = datetime.now(timezone.utc)
    with io.open(SEED_PATH, encoding="utf-8") as fh:
        seed = json.load(fh)
    existing = {int(g["steam_appid"]): g for g in seed if g.get("steam_appid")}
    fetcher = DetailFetcher(cache_path)

    log(f"refreshing Steam prices for {len(existing)} catalog games (region={REGION})...")
    fetcher.ensure(list(existing))
    details, errors = fetcher.details, fetcher.errors
    if errors:
        log(f"  {len(errors)} requests failed (existing ones are kept unchanged)")

    kept_existing = []
    for appid in existing:
        if appid in EXCLUDE_APPIDS:
            continue
        if appid in errors:
            kept_existing.append(appid)
        elif appid in details and is_discounted(details[appid]):
            kept_existing.append(appid)
    log(f"  {len(kept_existing)} of {len(existing)} are still on sale")

    chosen_new = []
    slots = max(0, max_games - len(kept_existing))
    if slots > 0:
        log(f"scanning Steam specials for new deals (up to {pages} pages)...")
        candidates = search_deal_appids(pages)
        fresh = [a for a in candidates if a not in existing and a not in EXCLUDE_APPIDS]
        log(f"  {len(candidates)} deal apps found, {len(fresh)} not in the catalog")
        pool = []
        for start in range(0, len(fresh), 100):
            chunk = fresh[start:start + 100]
            fetcher.ensure(chunk)
            for appid in chunk:
                data = details.get(appid)
                if data and is_discounted(data) and rec_total(data) >= min_reviews and clean_text(data.get("short_description")):
                    pool.append(appid)
            log(f"  checked {min(start + 100, len(fresh))}/{len(fresh)} candidates, {len(pool)} qualify, {len(fetcher.errors)} errors")
            if len(pool) >= slots + 15:
                break
        pool.sort(key=lambda a: (-rec_total(details[a]), a))
        chosen_new = pool[:slots]
        log(f"  adding {len(chosen_new)} new Steam deals")
    else:
        log("  catalog is already full, skipping the new-deals scan")

    os.makedirs(IMG_DIR, exist_ok=True)
    used_slugs = {existing[a]["slug"] for a in kept_existing if a in existing}
    card_paths = {}
    for appid in chosen_new:
        base = slugify(details[appid].get("name") or str(appid))
        slug = base
        if slug in used_slugs:
            slug = f"{base}-{appid}"
        used_slugs.add(slug)
        card_paths[appid] = (slug, f"images/games/{slug}-card.jpg")

    selected = kept_existing + chosen_new
    selected.sort(key=lambda a: (-(rec_total(details[a]) if a in details else 0), a))
    chosen_new_set = set(chosen_new)

    # offer end dates from the Steam store page (also reused for new cover art)
    sale_ends = {}
    new_pages = {}
    log(f"checking Steam offer end dates for {len(selected)} games...")
    for index, appid in enumerate(selected, 1):
        if appid in errors:
            continue
        page = fetch_store_page(appid)
        if page:
            sale_ends[appid] = steam_end_iso(page, now)
            if appid in chosen_new_set:
                new_pages[appid] = page
        if index % 25 == 0:
            log(f"  end dates {index}/{len(selected)}")

    # download cover art for new Steam games not already on disk
    failed_new = set()
    pending = []
    for appid in chosen_new:
        rel = card_paths[appid][1]
        abs_path = os.path.join(ROOT, rel.replace("/", os.sep))
        if not os.path.exists(abs_path):
            pending.append((appid, abs_path))
    if pending:
        log(f"downloading cover art for {len(pending)} Steam games...")
        for index, (appid, abs_path) in enumerate(pending, 1):
            if not download_steam_card(appid, abs_path, details[appid], new_pages.get(appid)):
                failed_new.add(appid)
            if index % 25 == 0:
                log(f"  art {index}/{len(pending)} ({len(failed_new)} failed)")
        if failed_new:
            log(f"  skipped {len(failed_new)} Steam games whose cover art could not be downloaded")
        chosen_new = [a for a in chosen_new if a not in failed_new]
        selected = [a for a in selected if a not in failed_new]

    selected_set = set(selected)
    featured = [a for a in FEATURED_PREF if a in selected_set]
    for appid in selected:
        if len(featured) >= 4:
            break
        if appid not in featured:
            featured.append(appid)
    top_played = [a for a in TOP_PREF if a in selected_set and a not in featured]
    for appid in selected:
        if len(top_played) >= 6:
            break
        if appid not in top_played and appid not in featured:
            top_played.append(appid)

    entries = []
    for index, appid in enumerate(selected, 1):
        old = existing.get(appid)
        if appid in errors and old:
            entry = dict(old)
            if not isinstance(entry.get("offers"), list) or not entry["offers"]:
                apply_offers(
                    entry,
                    [steam_offer(appid, entry["price_old"], entry["price_new"], entry["discount"], old.get("sale_end"))],
                )
        elif appid in chosen_new:
            slug, card = card_paths[appid]
            entry = build_steam_entry(appid, details[appid], slug, card, card, None)
            apply_offers(
                entry,
                [steam_offer(appid, entry["price_old"], entry["price_new"], entry["discount"], sale_ends.get(appid))],
            )
        else:
            card = old["card_image"]
            product = old.get("product_image") or card
            most = old.get("most_image")
            if product != card and not os.path.exists(os.path.join(ROOT, product.replace("/", os.sep))):
                product = card
            if most and not os.path.exists(os.path.join(ROOT, most.replace("/", os.sep))):
                most = None
            entry = build_steam_entry(appid, details[appid], old["slug"], card, product, most)
            apply_offers(
                entry,
                [steam_offer(appid, entry["price_old"], entry["price_new"], entry["discount"], sale_ends.get(appid))],
            )
        entry["featured"] = 1 if appid in featured else 0
        entry["top_played"] = 1 if appid in top_played else 0
        entry["sort"] = index
        entries.append(entry)

    # attach Epic offers to games that also exist on Epic
    epic_matched = 0
    matched_norms = set()
    matched_epic_slugs = set()
    if use_epic:
        log(f"looking up {len(entries)} games on Epic Games...")
        for index, entry in enumerate(entries, 1):
            offer = find_epic_offer(entry["title"], now)
            if offer:
                apply_offers(entry, list(entry["offers"]) + [offer])
                epic_matched += 1
                matched_norms.add(norm_title(entry["title"]))
                matched_epic_slugs.add(offer["url"].rsplit("/", 1)[-1])
            if index % 25 == 0:
                log(f"  Epic lookup {index}/{len(entries)} ({epic_matched} matches)")
        log(f"  {epic_matched} games have an Epic offer")

    # Epic-only deals
    epic_entries = []
    if use_epic and epic_extra > 0:
        exclude_norms = {norm_title(e["title"]) for e in entries} | matched_norms
        log(f"scanning Epic on-sale base games (up to {epic_pages} pages of 100)...")
        pool = epic_extra_candidates(epic_pages, now, exclude_norms, matched_epic_slugs)
        log(f"  {len(pool)} Epic-only candidates qualify")
        for offer, el, desc in pool:
            if len(epic_entries) >= epic_extra:
                break
            title = clean_text(el.get("title"))
            base = slugify(title)
            slug = base
            if slug in used_slugs:
                slug = f"{base}-epic"
            if slug in used_slugs:
                continue
            card_rel, product_rel = download_epic_images(slug, el)
            if not card_rel:
                log(f"  skipped Epic game (image failed): {title}")
                continue
            used_slugs.add(slug)
            genre = epic_genre(title, desc)
            seller = ((el.get("seller") or {}).get("name") or "Epic Games Store").strip()
            entry = {
                "slug": slug,
                "steam_appid": None,
                "title": title,
                "banner_title": title,
                "genre": genre,
                "is_free": 0,
                "card_image": card_rel,
                "most_image": None,
                "product_image": product_rel,
                "description": desc,
                "developer": seller,
                "publisher": seller,
                "release_date": epic_release_date(el.get("releaseDate")),
                "platforms": "Windows",
                "rating": None,
                "tags": f"{genre}, Epic Games",
                "featured": 0,
                "top_played": 0,
                "sort": 0,
            }
            apply_offers(entry, [offer])
            epic_entries.append(entry)
        log(f"  adding {len(epic_entries)} Epic-only deals")

    # GOG offers, GOG-only deals and limited-time free giveaways
    gog_entries = []
    gog_free = 0
    if use_gog:
        giveaways = find_gog_giveaways(now)
        giveaway_by_norm = {}
        for gw in giveaways:
            giveaway_by_norm[norm_title(gw["title"])] = gw
        if giveaways:
            log(f"  {len(giveaways)} GOG limited-time giveaway(s) found: {', '.join(g['title'] for g in giveaways)}")
        log("scanning GOG discounted catalog...")
        gog_pool = gog_discounted_pool()
        log(f"  {len(gog_pool)} discounted GOG products")
        gog_by_norm = {}
        for product in gog_pool:
            key = norm_title(product.get("title"))
            if key and key not in gog_by_norm:
                gog_by_norm[key] = product

        gog_matched = 0
        for entry in entries + epic_entries:
            key = norm_title(entry["title"])
            gw = giveaway_by_norm.get(key)
            if gw:
                offer = gw["offer"]
            else:
                product = gog_by_norm.get(key)
                offer = gog_offer(product) if product else None
            if offer:
                apply_offers(entry, [o for o in entry["offers"] if o["platform"] != "gog"] + [offer])
                gog_matched += 1
        log(f"  {gog_matched} games have a GOG offer")

        exclude_norms = {norm_title(e["title"]) for e in entries + epic_entries} | set(giveaway_by_norm)
        candidates, seen_norms = [], set()
        for product in gog_pool:
            key = norm_title(product.get("title"))
            if not key or key in exclude_norms or key in seen_norms:
                continue
            offer = gog_offer(product)
            if not offer:
                continue
            if offer["discount"] < GOG_MIN_DISCOUNT or offer["price_old"] < GOG_MIN_ORIGINAL:
                continue
            if (product.get("reviewsCount") or 0) < GOG_MIN_REVIEWS:
                continue
            seen_norms.add(key)
            candidates.append((product, offer))
        candidates.sort(
            key=lambda item: (-(item[0].get("reviewsCount") or 0), item[1]["price_new"], item[0].get("title") or "")
        )
        log(f"  {len(candidates)} GOG-only candidates qualify")
        added_norms = set()
        for product, offer in candidates:
            if len(gog_entries) >= gog_extra:
                break
            key = norm_title(product.get("title"))
            if key in added_norms:
                continue
            title = clean_text(product.get("title"))
            base = slugify(title)
            slug = base
            if slug in used_slugs:
                slug = f"{base}-gog"
            if slug in used_slugs:
                continue
            card_rel, product_rel = download_gog_images(slug, product)
            if not card_rel:
                log(f"  skipped GOG game (image failed): {title}")
                continue
            desc = gog_description(product)
            if len(desc) < 30:
                continue
            added_norms.add(key)
            used_slugs.add(slug)
            gog_entries.append(build_gog_entry(slug, product, desc, card_rel, product_rel, offer))
        log(f"  adding {len(gog_entries)} GOG-only deals")

        # free-for-a-limited-time giveaways that are not in the catalog yet
        have_norms = {norm_title(e["title"]) for e in entries + epic_entries + gog_entries}
        for gw in giveaways:
            key = norm_title(gw["title"])
            if key in have_norms:
                continue
            product = gog_by_norm.get(key) or gw["product"]
            title = clean_text(product.get("title"))
            base = slugify(title)
            slug = base
            if slug in used_slugs:
                slug = f"{base}-gog"
            if slug in used_slugs:
                continue
            card_rel, product_rel = download_gog_images(slug, product)
            if not card_rel:
                log(f"  skipped GOG giveaway (image failed): {title}")
                continue
            desc = gog_description(product)
            if len(desc) < 30:
                continue
            used_slugs.add(slug)
            have_norms.add(key)
            gog_entries.append(build_gog_entry(slug, product, desc, card_rel, product_rel, gw["offer"]))
            gog_free += 1
        log(f"  adding {gog_free} GOG limited-time free giveaways")

    all_entries = entries + epic_entries + gog_entries
    for index, entry in enumerate(all_entries, 1):
        entry["sort"] = index

    if not all_entries:
        log("no games left after refresh - keeping the current catalog unchanged")
        return 1

    with io.open(SEED_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(all_entries, fh, indent=4, ensure_ascii=False)
        fh.write("\n")

    # drop image files that no longer belong to any game (keep admin custom games)
    referenced = set()
    custom_entries = load_custom_entries()
    for e in all_entries + custom_entries:
        for key in ("card_image", "product_image", "most_image"):
            if e.get(key):
                referenced.add(os.path.basename(e[key]))
    removed_files = 0
    for name in os.listdir(IMG_DIR):
        if name not in referenced and os.path.isfile(os.path.join(IMG_DIR, name)):
            try:
                os.remove(os.path.join(IMG_DIR, name))
                removed_files += 1
            except OSError:
                pass

    result = "ok"
    try:
        import server
        server.init_db()
    except Exception as exc:
        result = f"db sync failed: {exc}"
        log(f"  WARNING: {result}")

    old_ids = set(existing)
    final_ids = set(e["steam_appid"] for e in entries)
    with_epic = sum(1 for e in all_entries if any(o.get("platform") == "epic" for o in e.get("offers") or []))
    with_gog = sum(1 for e in all_entries if any(o.get("platform") == "gog" for o in e.get("offers") or []))
    gog_free_total = sum(
        1
        for e in all_entries
        if any(o.get("platform") == "gog" and o.get("price_new") == 0 for o in e.get("offers") or [])
    )
    summary = (
        f"{time.strftime('%Y-%m-%d %H:%M:%S')} catalog={len(all_entries)} "
        f"steam={len(entries)} epic_only={len(epic_entries)} with_epic_offer={with_epic} "
        f"gog_only={len(gog_entries)} with_gog_offer={with_gog} gog_free={gog_free_total} "
        f"added={len(final_ids - old_ids)} removed={len(old_ids - final_ids)} "
        f"images_cleaned={removed_files} db={result}"
    )
    log(summary)
    try:
        with io.open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(summary + "\n")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Refresh the mydelfi catalog from Steam, Epic Games and GOG deals (USD).")
    parser.add_argument("--max", type=int, default=MAX_GAMES, help="maximum number of Steam games in the catalog")
    parser.add_argument("--pages", type=int, default=SCAN_PAGES, help="Steam search pages of 100 deals to scan")
    parser.add_argument("--min-reviews", type=int, default=MIN_REVIEWS, help="minimum Steam reviews for new games")
    parser.add_argument("--epic-extra", type=int, default=EPIC_EXTRA, help="maximum Epic-only games to add")
    parser.add_argument("--epic-pages", type=int, default=EPIC_SCAN_PAGES, help="Epic on-sale pages of 100 to scan")
    parser.add_argument("--no-epic", action="store_true", help="skip all Epic Games lookups")
    parser.add_argument("--gog-extra", type=int, default=GOG_EXTRA, help="maximum GOG-only games to add")
    parser.add_argument("--no-gog", action="store_true", help="skip all GOG lookups")
    args = parser.parse_args()
    sys.exit(
        run(
            args.max,
            args.pages,
            args.min_reviews,
            os.environ.get("LUGX_DETAILS_CACHE", ""),
            epic_extra=args.epic_extra,
            epic_pages=args.epic_pages,
            use_epic=not args.no_epic,
            gog_extra=args.gog_extra,
            use_gog=not args.no_gog,
        )
    )
