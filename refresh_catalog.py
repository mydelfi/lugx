"""Refresh the LUGX game catalog from Steam deals (Egypt region).

Run manually:
    python refresh_catalog.py

Or schedule it (e.g. daily on PythonAnywhere) so prices and deals stay current:
    python3 /home/mydelfi/lugx/refresh_catalog.py

What it does:
  * refreshes price / discount of every game already in data/seed-games.json
  * removes games whose discount has ended
  * scans current Steam specials (Egypt region) and adds popular discounted
    games that are not in the catalog yet, with their cover art
  * re-seeds the local SQLite database when the catalog changes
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
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
SEED_PATH = os.path.join(ROOT, "data", "seed-games.json")
IMG_DIR = os.path.join(ROOT, "images", "games")
LOG_PATH = os.path.join(ROOT, "data", "refresh.log")

REGION = "eg"
STORE = "https://store.steampowered.com"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
AGE_COOKIES = (
    "birthtime=283993201; mature_content=1; wants_mature_content=1; "
    "lastagecheckage=1-January-1980; Steam_Language=english"
)
DETAIL_FILTERS = (
    "basic,genres,categories,price_overview,recommendations,metacritic,"
    "release_date,developers,publishers,platforms,short_description"
)

MAX_GAMES = 150
SCAN_PAGES = 5
MIN_REVIEWS = 100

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


def log(msg):
    print(msg, flush=True)


def fetch(url, headers=None, retries=5, timeout=20):
    hdrs = {"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        hdrs.update(headers)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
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


def fetch_details(appid):
    time.sleep(0.25)
    url = f"{STORE}/api/appdetails?appids={appid}&cc={REGION}&l=english&filters={DETAIL_FILTERS}"
    node = json.loads(fetch(url)).get(str(appid)) or {}
    if not node.get("success"):
        return "none", None
    return "ok", node.get("data")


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


def clean_text(raw):
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def slugify(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    return slug or "game"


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


def build_entry(appid, data, slug, card_image, product_image, most_image):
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


def download_card(appid, dest, data):
    time.sleep(0.25)
    candidates = []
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


def run(max_games, pages, min_reviews, cache_path=""):
    with io.open(SEED_PATH, encoding="utf-8") as fh:
        seed = json.load(fh)
    existing = {int(g["steam_appid"]): g for g in seed if g.get("steam_appid")}
    fetcher = DetailFetcher(cache_path)

    log(f"refreshing prices for {len(existing)} catalog games (region={REGION})...")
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
        log(f"  adding {len(chosen_new)} new deals")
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
        card_paths[appid] = f"images/games/{slug}-card.jpg"

    # download cover art for new games not already on disk
    failed_new = set()
    pending = []
    for appid in chosen_new:
        abs_path = os.path.join(ROOT, card_paths[appid].replace("/", os.sep))
        if not os.path.exists(abs_path):
            pending.append((appid, abs_path))
    if pending:
        log(f"downloading cover art for {len(pending)} games...")
        for index, (appid, abs_path) in enumerate(pending, 1):
            if not download_card(appid, abs_path, details[appid]):
                failed_new.add(appid)
            if index % 25 == 0:
                log(f"  art {index}/{len(pending)} ({len(failed_new)} failed)")
        chosen_new = [a for a in chosen_new if a not in failed_new]
        if failed_new:
            log(f"  skipped {len(failed_new)} games whose cover art could not be downloaded")

    selected = kept_existing + chosen_new
    selected.sort(key=lambda a: (-(rec_total(details[a]) if a in details else 0), a))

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
        elif appid in chosen_new:
            slug = card_paths[appid].rsplit("/", 1)[1][:-len("-card.jpg")]
            card = card_paths[appid]
            entry = build_entry(appid, details[appid], slug, card, card, None)
        else:
            card = old["card_image"]
            product = old.get("product_image") or card
            most = old.get("most_image")
            if product != card and not os.path.exists(os.path.join(ROOT, product.replace("/", os.sep))):
                product = card
            if most and not os.path.exists(os.path.join(ROOT, most.replace("/", os.sep))):
                most = None
            entry = build_entry(appid, details[appid], old["slug"], card, product, most)
        entry["featured"] = 1 if appid in featured else 0
        entry["top_played"] = 1 if appid in top_played else 0
        entry["sort"] = index
        entries.append(entry)

    with io.open(SEED_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(entries, fh, indent=4, ensure_ascii=False)
        fh.write("\n")

    # drop image files that no longer belong to any game
    referenced = set()
    for e in entries:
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
    summary = (
        f"{time.strftime('%Y-%m-%d %H:%M:%S')} catalog={len(entries)} "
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
    parser = argparse.ArgumentParser(description="Refresh the LUGX catalog from Steam deals.")
    parser.add_argument("--max", type=int, default=MAX_GAMES, help="maximum number of games in the catalog")
    parser.add_argument("--pages", type=int, default=SCAN_PAGES, help="search pages of 100 deals to scan")
    parser.add_argument("--min-reviews", type=int, default=MIN_REVIEWS, help="minimum Steam reviews for new games")
    args = parser.parse_args()
    sys.exit(run(args.max, args.pages, args.min_reviews, os.environ.get("LUGX_DETAILS_CACHE", "")))
