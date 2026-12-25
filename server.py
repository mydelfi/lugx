"""mydelfi store - tiny backend + static server (Python stdlib only).

Local run:  python server.py   ->  http://localhost:3001
WSGI host:  wsgi.py exposes `application` (see wsgi.py)

No public accounts: the store is open to everyone, and the admin panel is
protected by a secret admin key (ADMIN_KEY env var or data/admin_key.txt).
"""

import base64
import hashlib
import hmac
import http.cookies
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("LUGX_DATA_DIR") or os.path.join(ROOT, "data")
DB_PATH = os.path.join(DATA_DIR, "lugx.db")
SEED_PATH = os.path.join(ROOT, "data", "seed-games.json")
CUSTOM_PATH = os.path.join(DATA_DIR, "custom-games.json")
ADMIN_KEY_PATH = os.path.join(DATA_DIR, "admin_key.txt")
IMG_DIR = os.path.join(ROOT, "images", "games")
PORT = int(os.environ.get("PORT", "3001"))
HOST = os.environ.get("HOST") or ("0.0.0.0" if "PORT" in os.environ else "127.0.0.1")

ADMIN_COOKIE = "mydelfi_admin"
ADMIN_TTL = 7 * 24 * 60 * 60  # 7 days
MAX_JSON_BODY = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024
VID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
GENRES = ["Action", "Adventure", "RPG", "Racing", "Sports", "Strategy", "Simulation", "Casual", "Indie"]

VISIT_WINDOW = 30 * 60  # count one visit per visitor per 30 minutes
ACTIVE_WINDOW = 90  # a visitor counts as online for 90 seconds after a heartbeat
PRESENCE = {}
PRESENCE_LOCK = threading.Lock()


# --------------------------------------------------------------------------
# database
# --------------------------------------------------------------------------

def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def slugify(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    return slug or "game"


def load_custom_entries():
    if not os.path.exists(CUSTOM_PATH):
        return []
    try:
        with open(CUSTOM_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_custom_entries(entries):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = CUSTOM_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(entries, fh, indent=4, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, CUSTOM_PATH)


def game_params(entry, custom=0, sort=None):
    offers = entry.get("offers") or []
    cheapest = entry.get("cheapest_platform")
    if not cheapest and offers:
        cheapest = min(
            offers, key=lambda o: (o.get("price_new", 0), 0 if o.get("platform") == "steam" else 1)
        ).get("platform")
    if not cheapest and entry.get("steam_appid"):
        cheapest = "steam"
    return {
        "slug": entry["slug"],
        "steam_appid": entry.get("steam_appid"),
        "title": entry["title"],
        "banner_title": entry.get("banner_title") or entry["title"],
        "genre": entry.get("genre") or "Action",
        "price_old": entry.get("price_old"),
        "price_new": entry.get("price_new") or 0,
        "discount": entry.get("discount") or 0,
        "is_free": entry.get("is_free") or 0,
        "card_image": entry.get("card_image") or "",
        "most_image": entry.get("most_image"),
        "product_image": entry.get("product_image"),
        "description": entry.get("description") or "",
        "developer": entry.get("developer"),
        "publisher": entry.get("publisher"),
        "release_date": entry.get("release_date"),
        "platforms": entry.get("platforms"),
        "rating": entry.get("rating"),
        "tags": entry.get("tags"),
        "featured": entry.get("featured") or 0,
        "top_played": entry.get("top_played") or 0,
        "sort": entry.get("sort") or 0 if sort is None else sort,
        "sale_end": entry.get("sale_end"),
        "cheapest_platform": cheapest,
        "offers_json": json.dumps(offers, ensure_ascii=False),
        "custom": custom,
    }


INSERT_SQL = """INSERT OR IGNORE INTO games (slug, steam_appid, title, banner_title, genre,
        price_old, price_new, discount, is_free, card_image, most_image,
        product_image, description, developer, publisher, release_date,
        platforms, rating, tags, featured, top_played, sort,
        sale_end, cheapest_platform, offers_json, custom)
    VALUES (:slug, :steam_appid, :title, :banner_title, :genre,
        :price_old, :price_new, :discount, :is_free, :card_image, :most_image,
        :product_image, :description, :developer, :publisher, :release_date,
        :platforms, :rating, :tags, :featured, :top_played, :sort,
        :sale_end, :cheapest_platform, :offers_json, :custom)"""


def init_db(reseed_games=False):
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS games (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            slug          TEXT NOT NULL UNIQUE,
            steam_appid   INTEGER,
            title         TEXT NOT NULL,
            banner_title  TEXT,
            genre         TEXT NOT NULL,
            price_old     REAL,
            price_new     REAL NOT NULL DEFAULT 0,
            discount      INTEGER NOT NULL DEFAULT 0,
            is_free       INTEGER NOT NULL DEFAULT 0,
            card_image    TEXT NOT NULL,
            most_image    TEXT,
            product_image TEXT,
            description   TEXT NOT NULL,
            developer     TEXT,
            publisher     TEXT,
            release_date  TEXT,
            platforms     TEXT,
            rating        INTEGER,
            tags          TEXT,
            featured      INTEGER NOT NULL DEFAULT 0,
            top_played    INTEGER NOT NULL DEFAULT 0,
            sort          INTEGER NOT NULL DEFAULT 0,
            sale_end      TEXT,
            cheapest_platform TEXT,
            offers_json   TEXT,
            custom        INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS meta (
            key   TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS visits (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            vid        TEXT NOT NULL,
            path       TEXT,
            created_at INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS visits_created ON visits (created_at);
        CREATE INDEX IF NOT EXISTS visits_vid ON visits (vid, created_at);
        """
    )

    cols = {r["name"] for r in conn.execute("PRAGMA table_info(games)").fetchall()}
    for name, decl in (
        ("sale_end", "TEXT"),
        ("cheapest_platform", "TEXT"),
        ("offers_json", "TEXT"),
        ("custom", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if name not in cols:
            conn.execute(f"ALTER TABLE games ADD COLUMN {name} {decl}")

    seed_hash = None
    if os.path.exists(SEED_PATH):
        with open(SEED_PATH, "rb") as fh:
            seed_hash = hashlib.sha256(fh.read()).hexdigest()
    row = conn.execute("SELECT value FROM meta WHERE key = 'seed_hash'").fetchone()
    stored_hash = row["value"] if row else None
    count = conn.execute("SELECT COUNT(*) AS c FROM games WHERE custom = 0").fetchone()["c"]

    # the catalog is a mirror of the seed file, so re-seed whenever seed-games.json changes
    if seed_hash and (reseed_games or count == 0 or stored_hash != seed_hash):
        seed = json.load(open(SEED_PATH, encoding="utf-8"))
        conn.execute("DELETE FROM games WHERE custom = 0")
        conn.executemany(INSERT_SQL, [game_params(e) for e in seed])
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('seed_hash', ?)", (seed_hash,))
        print(f"seeded {len(seed)} games")

    # admin-added games live in custom-games.json; make sure every one of them is in the DB
    custom = load_custom_entries()
    existing_slugs = {r["slug"] for r in conn.execute("SELECT slug FROM games").fetchall()}
    base_sort = 5000
    missing = [e for e in custom if e.get("slug") and e["slug"] not in existing_slugs]
    if missing:
        conn.executemany(
            INSERT_SQL,
            [game_params(e, custom=1, sort=base_sort + i) for i, e in enumerate(missing)],
        )
        print(f"restored {len(missing)} custom game(s)")
    conn.commit()
    conn.close()


# --------------------------------------------------------------------------
# admin key / cookie helpers
# --------------------------------------------------------------------------

def admin_key():
    env = os.environ.get("ADMIN_KEY", "").strip()
    if env:
        return env
    try:
        with open(ADMIN_KEY_PATH, encoding="utf-8") as fh:
            key = fh.read().strip()
        if key:
            return key
    except OSError:
        pass
    key = "mydelfi-" + secrets.token_urlsafe(18)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(ADMIN_KEY_PATH, "w", encoding="utf-8") as fh:
            fh.write(key + "\n")
        print(f"admin key created -> {ADMIN_KEY_PATH}")
    except OSError:
        return ""
    return key


def admin_sign(expiry):
    key = admin_key()
    return hmac.new(key.encode("utf-8"), f"admin:{expiry}".encode("utf-8"), hashlib.sha256).hexdigest()


def admin_cookie_value(token="", max_age=ADMIN_TTL, secure=False):
    sec = "; Secure" if secure else ""
    return f"{ADMIN_COOKIE}={token}; HttpOnly; Path=/; SameSite=Lax{sec}; Max-Age={max_age}"


def is_admin(cookie_header):
    if not cookie_header:
        return False
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(cookie_header)
    except http.cookies.CookieError:
        return False
    if ADMIN_COOKIE not in jar:
        return False
    raw = jar[ADMIN_COOKIE].value
    try:
        expiry_s, sig = raw.split(".", 1)
        expiry = int(expiry_s)
    except Exception:
        return False
    if expiry < int(time.time()):
        return False
    expected = admin_sign(expiry)
    return bool(expected) and hmac.compare_digest(sig, expected)


# --------------------------------------------------------------------------
# visitors / presence helpers
# --------------------------------------------------------------------------

def touch_presence(vid):
    now = int(time.time())
    with PRESENCE_LOCK:
        PRESENCE[vid] = now
        if len(PRESENCE) > 5000:
            stale = [k for k, ts in PRESENCE.items() if now - ts > 300]
            for k in stale:
                PRESENCE.pop(k, None)


def active_now():
    now = int(time.time())
    with PRESENCE_LOCK:
        return sum(1 for ts in PRESENCE.values() if now - ts <= ACTIVE_WINDOW)


def visitor_stats(conn):
    now = int(time.time())
    day_start = now - (now % 86400)
    one = conn.execute(
        """SELECT COUNT(*) AS visits, COUNT(DISTINCT vid) AS visitors,
                  COALESCE(SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END), 0) AS visits_today
           FROM visits""",
        (day_start,),
    ).fetchone()
    visitors_today = conn.execute(
        "SELECT COUNT(DISTINCT vid) AS c FROM visits WHERE created_at >= ?", (day_start,)
    ).fetchone()["c"]
    games = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
    return {
        "games": games,
        "visits": one["visits"],
        "visitors": one["visitors"],
        "visitsToday": one["visits_today"],
        "visitorsToday": visitors_today,
        "activeNow": active_now(),
    }


# --------------------------------------------------------------------------
# game helpers
# --------------------------------------------------------------------------

def game_offers(row):
    try:
        raw = json.loads(row["offers_json"] or "[]")
    except Exception:
        raw = []
    offers = []
    for o in raw if isinstance(raw, list) else []:
        if not isinstance(o, dict) or not o.get("url"):
            continue
        offers.append(
            {
                "platform": o.get("platform") or "steam",
                "id": str(o.get("id") or ""),
                "url": o.get("url"),
                "priceOld": o.get("price_old"),
                "priceNew": o.get("price_new"),
                "discount": o.get("discount") or 0,
                "currency": o.get("currency") or "USD",
                "saleEnd": o.get("sale_end"),
            }
        )
    if not offers and row["steam_appid"] and not row["custom"]:
        offers.append(
            {
                "platform": "steam",
                "id": str(row["steam_appid"]),
                "url": f"https://store.steampowered.com/app/{row['steam_appid']}/",
                "priceOld": row["price_old"],
                "priceNew": row["price_new"],
                "discount": row["discount"],
                "currency": "USD",
                "saleEnd": row["sale_end"],
            }
        )
    return offers


def game_public(row):
    keys = row.keys()
    return {
        "id": row["id"],
        "slug": row["slug"],
        "steamAppId": row["steam_appid"],
        "title": row["title"],
        "bannerTitle": row["banner_title"] or row["title"],
        "genre": row["genre"],
        "priceOld": row["price_old"],
        "priceNew": row["price_new"],
        "discount": row["discount"],
        "isFree": bool(row["is_free"]),
        "cardImage": row["card_image"],
        "mostImage": row["most_image"] or row["card_image"],
        "productImage": row["product_image"] or row["card_image"],
        "description": row["description"],
        "developer": row["developer"],
        "publisher": row["publisher"],
        "releaseDate": row["release_date"],
        "platforms": row["platforms"],
        "rating": row["rating"],
        "tags": [t.strip() for t in (row["tags"] or "").split(",") if t.strip()],
        "featured": bool(row["featured"]),
        "topPlayed": bool(row["top_played"]),
        "saleEnd": row["sale_end"] if "sale_end" in keys else None,
        "cheapestPlatform": row["cheapest_platform"] if "cheapest_platform" in keys else None,
        "offers": game_offers(row),
        "custom": bool(row["custom"]) if "custom" in keys else False,
    }


# --------------------------------------------------------------------------
# API routes - transport agnostic (used by server.py and wsgi.py)
# Each route returns (status, payload_dict, cookie_header_or_None)
# --------------------------------------------------------------------------

_SEARCH_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _search_words(text):
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return _SEARCH_WORD_RE.findall(text)


def _search_score(row, tokens):
    # Every token must match the start of a word somewhere in the game data
    # (title, genre, tags, developer, publisher, description) so a query like
    # "fe" matches "Fallen Feathers" but not "wildlife" or "defense".
    # Tags, developer, publisher and description need at least 3 letters.
    title_words = _search_words(row["title"])
    title = " ".join(title_words)
    fields = {
        "genre": (55, _search_words(row["genre"])),
        "tags": (40, _search_words(row["tags"])),
        "developer": (32, _search_words(row["developer"])),
        "publisher": (32, _search_words(row["publisher"])),
        "description": (12, _search_words(row["description"])),
    }

    score = 0
    for token in tokens:
        best = 0
        for word in title_words:
            if word == token:
                best = max(best, 140)
            elif word.startswith(token):
                best = max(best, 110)
        for weight, words in fields.values():
            if weight <= 40 and len(token) < 3:
                continue
            if any(w.startswith(token) for w in words):
                best = max(best, weight)
        if not best:
            return None
        score += best

    phrase = " ".join(tokens)
    if title == phrase:
        score += 1200
    elif title.startswith(phrase):
        score += 500
    elif (" " + phrase) in (" " + title):
        score += 350
    return score


def api_games(conn, query):
    def arg(name):
        return (query.get(name) or [""])[0].strip()

    q = arg("q")
    genre = arg("genre")
    free = arg("free") == "1"
    featured = arg("featured") == "1"
    top = arg("top") == "1"

    where, args = [], []
    tokens = []
    if featured:
        where.append("featured = 1")
    elif top:
        where.append("top_played = 1")
    else:
        if q:
            tokens = _search_words(q)
        if genre:
            where.append("genre = ? COLLATE NOCASE")
            args.append(genre)
        if free:
            where.append("is_free = 1")

    sql = "SELECT * FROM games"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY sort ASC, id ASC"
    rows = conn.execute(sql, args).fetchall()

    if q and not featured and not top:
        if tokens:
            scored = []
            for row in rows:
                score = _search_score(row, tokens)
                if score is not None:
                    scored.append((score, row["sort"], row["id"], row))
            scored.sort(key=lambda item: (-item[0], item[1], item[2]))
            rows = [item[3] for item in scored]
        else:
            rows = []

    genres = [
        {"name": r["genre"], "count": r["count"]}
        for r in conn.execute(
            "SELECT genre, COUNT(*) AS count FROM games GROUP BY genre ORDER BY count DESC, genre ASC"
        ).fetchall()
    ]
    free_count = conn.execute("SELECT COUNT(*) AS c FROM games WHERE is_free = 1").fetchone()["c"]

    return (
        200,
        {
            "games": [game_public(r) for r in rows],
            "genres": genres,
            "freeCount": free_count,
            "total": len(rows),
        },
        None,
    )


def api_add_game(conn, body):
    title = str(body.get("title") or "").strip()
    if len(title) < 2 or len(title) > 120:
        return 400, {"error": "Title must be 2-120 characters."}, None

    genre = str(body.get("genre") or "").strip()
    if not genre:
        return 400, {"error": "Please choose a genre."}, None
    genre = next((g for g in GENRES if g.lower() == genre.lower()), genre[:30].title())

    try:
        price_new = round(float(body.get("priceNew")), 2)
        price_old = round(float(body.get("priceOld") if body.get("priceOld") not in (None, "") else price_new), 2)
    except (TypeError, ValueError):
        return 400, {"error": "Prices must be numbers."}, None
    if price_new <= 0 or price_new > 1000 or price_old <= 0 or price_old > 1000:
        return 400, {"error": "Prices must be between 0 and 1000 USD."}, None
    if price_old < price_new:
        price_old = price_new
    discount = int(round((1 - price_new / price_old) * 100)) if price_old > price_new else 0

    description = str(body.get("description") or "").strip()
    if len(description) < 5:
        return 400, {"error": "Please write a short description."}, None
    description = description[:2000]

    developer = str(body.get("developer") or "").strip()[:80]
    publisher = str(body.get("publisher") or "").strip()[:80]
    release_date = str(body.get("releaseDate") or "").strip()[:30]
    platforms = str(body.get("platforms") or "").strip()[:60] or "Windows"

    tags = str(body.get("tags") or "").strip()[:200]
    if not tags:
        tags = genre

    rating = None
    raw_rating = body.get("rating")
    if raw_rating not in (None, ""):
        try:
            rating = int(raw_rating)
        except (TypeError, ValueError):
            rating = None
        if rating is not None and not (0 <= rating <= 100):
            rating = None

    sale_end = None
    raw_end = str(body.get("saleEnd") or "").strip()
    if raw_end:
        m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", raw_end)
        if m:
            sale_end = f"{m.group(1)}T{m.group(2)}:00Z"
        elif re.match(r"^\d{4}-\d{2}-\d{2}$", raw_end):
            sale_end = f"{raw_end}T18:00:00Z"

    store_url = str(body.get("storeUrl") or "").strip()
    if store_url and not re.match(r"^https?://", store_url, re.I):
        return 400, {"error": "Store link must start with http:// or https://"}, None
    store_url = store_url[:300]
    platform = str(body.get("platform") or "steam").strip().lower()
    if platform not in ("steam", "epic", "gog"):
        platform = "steam"

    image = str(body.get("image") or "").strip()
    m = re.match(r"^data:image/(jpeg|jpg|png|webp);base64,(.+)$", image, re.S | re.I)
    if not m:
        return 400, {"error": "Please upload a cover image (JPG, PNG or WebP)."}, None
    ext = ".jpg" if m.group(1).lower() in ("jpeg", "jpg") else "." + m.group(1).lower()
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except Exception:
        return 400, {"error": "The cover image could not be read."}, None
    if len(raw) < 2000:
        return 400, {"error": "The cover image is too small."}, None
    if len(raw) > MAX_IMAGE_BYTES:
        return 400, {"error": "The cover image is too large (max 4 MB)."}, None

    base = slugify(title)[:70].strip("-") or "game"
    slug = base
    n = 2
    while conn.execute("SELECT 1 FROM games WHERE slug = ?", (slug,)).fetchone():
        slug = f"{base}-{n}"
        n += 1

    os.makedirs(IMG_DIR, exist_ok=True)
    image_rel = f"images/games/{slug}-card{ext}"
    try:
        with open(os.path.join(IMG_DIR, f"{slug}-card{ext}"), "wb") as fh:
            fh.write(raw)
    except OSError:
        return 500, {"error": "Could not save the cover image."}, None

    offers = []
    if store_url:
        offers.append(
            {
                "platform": platform,
                "id": "manual",
                "url": store_url,
                "price_old": price_old,
                "price_new": price_new,
                "discount": discount,
                "currency": "USD",
                "sale_end": sale_end,
            }
        )

    max_sort = conn.execute("SELECT COALESCE(MAX(sort), 0) AS m FROM games").fetchone()["m"]
    entry = {
        "slug": slug,
        "steam_appid": None,
        "title": title,
        "banner_title": title,
        "genre": genre,
        "price_old": price_old,
        "price_new": price_new,
        "discount": discount,
        "is_free": 0,
        "card_image": image_rel,
        "most_image": None,
        "product_image": image_rel,
        "description": description,
        "developer": developer,
        "publisher": publisher,
        "release_date": release_date,
        "platforms": platforms,
        "rating": rating,
        "tags": tags,
        "featured": 0,
        "top_played": 0,
        "sort": max_sort + 1,
        "sale_end": sale_end,
        "cheapest_platform": platform if offers else None,
        "offers": offers,
    }
    conn.execute(INSERT_SQL, game_params(entry, custom=1, sort=max_sort + 1))
    custom = load_custom_entries()
    custom.append(entry)
    save_custom_entries(custom)
    conn.commit()
    row = conn.execute("SELECT * FROM games WHERE slug = ?", (slug,)).fetchone()
    return 201, {"game": game_public(row)}, None


def api_get_route(conn, path, query, cookie_header):
    if path == "/api/stats":
        games = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
        return 200, {"games": games}, None

    if path == "/api/games":
        return api_games(conn, query)

    if path.startswith("/api/games/"):
        slug = urllib.parse.unquote(path[len("/api/games/"):])
        row = conn.execute("SELECT * FROM games WHERE slug = ?", (slug,)).fetchone()
        if not row:
            return 404, {"error": "Game not found."}, None
        return 200, {"game": game_public(row)}, None

    if path == "/api/admin/overview":
        if not is_admin(cookie_header):
            return 401, {"error": "Admin key required."}, None
        games = [
            game_public(r)
            for r in conn.execute("SELECT * FROM games ORDER BY sort ASC, id ASC").fetchall()
        ]
        stats = visitor_stats(conn)
        stats["games"] = len(games)
        return 200, {"stats": stats, "games": games}, None

    return 404, {"error": "Not found."}, None


def api_post_route(conn, path, body, cookie_header, secure=False):
    if path == "/api/admin/login":
        if body is None:
            return 400, {"error": "Invalid request."}, None
        given = str(body.get("key") or "").strip()
        expected = admin_key()
        if not expected or not given or not hmac.compare_digest(given, expected):
            time.sleep(0.4)
            return 401, {"error": "Wrong admin key."}, None
        expiry = int(time.time()) + ADMIN_TTL
        token = f"{expiry}.{admin_sign(expiry)}"
        return 200, {"ok": True}, admin_cookie_value(token, secure=secure)

    if path == "/api/admin/logout":
        return 200, {"ok": True}, admin_cookie_value("", max_age=0, secure=secure)

    if path == "/api/presence":
        if body is None:
            return 400, {"error": "Invalid request."}, None
        vid = str(body.get("vid") or "").strip()
        if not VID_RE.match(vid):
            return 400, {"error": "Invalid visitor id."}, None
        if is_admin(cookie_header):
            with PRESENCE_LOCK:
                PRESENCE.pop(vid, None)
            return 200, {"ok": True, "skipped": True}, None
        page_path = str(body.get("path") or "")[:120]
        now = int(time.time())
        touch_presence(vid)
        last = conn.execute(
            "SELECT MAX(created_at) AS t FROM visits WHERE vid = ?", (vid,)
        ).fetchone()["t"]
        if last is None or now - last >= VISIT_WINDOW:
            conn.execute(
                "INSERT INTO visits (vid, path, created_at) VALUES (?, ?, ?)",
                (vid, page_path, now),
            )
            conn.commit()
        return 200, {"ok": True}, None

    if path.startswith("/api/admin/"):
        if not is_admin(cookie_header):
            return 401, {"error": "Admin key required."}, None
        if body is None:
            return 400, {"error": "Invalid request."}, None

        if path == "/api/admin/games/add":
            return api_add_game(conn, body)

        if path == "/api/admin/games/delete":
            try:
                game_id = int(body.get("id"))
            except (TypeError, ValueError):
                return 400, {"error": "Invalid game."}, None
            row = conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
            if not row:
                return 404, {"error": "Game not found."}, None
            conn.execute("DELETE FROM games WHERE id = ?", (game_id,))
            conn.commit()
            if row["custom"]:
                custom = [e for e in load_custom_entries() if e.get("slug") != row["slug"]]
                save_custom_entries(custom)
                for key in ("card_image", "product_image", "most_image"):
                    rel = row[key]
                    if not rel or not rel.startswith("images/games/"):
                        continue
                    if conn.execute(
                        "SELECT 1 FROM games WHERE card_image = ? OR product_image = ? OR most_image = ?",
                        (rel, rel, rel),
                    ).fetchone():
                        continue
                    try:
                        os.remove(os.path.join(ROOT, rel.replace("/", os.sep)))
                    except OSError:
                        pass
            return 200, {"ok": True, "id": game_id}, None

        return 404, {"error": "Not found."}, None

    return 404, {"error": "Not found."}, None


# --------------------------------------------------------------------------
# static files helper (shared by server.py and wsgi.py)
# Blocks hidden files and the database / python sources.
# --------------------------------------------------------------------------

BLOCKED_SUFFIXES = (".py", ".db", ".db-wal", ".db-shm", ".txt")


def static_file(path):
    """Return (target_file, content_type) or (None, status_code)."""
    if path == "/":
        path = "/index.html"
    rel = urllib.parse.unquote(path).lstrip("/")
    if not rel or "\x00" in rel:
        return None, 404
    if any(part.startswith(".") for part in rel.replace("\\", "/").split("/")):
        return None, 404
    target = os.path.realpath(os.path.join(ROOT, rel))
    root_real = os.path.realpath(ROOT)
    if not (target == root_real or target.startswith(root_real + os.sep)):
        return None, 403
    if os.path.isdir(target) or not os.path.isfile(target):
        return None, 404
    if target.lower().endswith(BLOCKED_SUFFIXES):
        return None, 404
    if rel.replace("\\", "/").startswith("data/"):
        return None, 404

    ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
    if ctype in ("text/html", "text/css", "text/javascript", "application/javascript", "application/json", "image/svg+xml"):
        ctype += "; charset=utf-8"
    return target, ctype


# --------------------------------------------------------------------------
# local HTTP handler
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "MydelfiServer/1.0"

    # ---------- low level ----------

    def send_json(self, status, payload, cookie=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0 or length > MAX_JSON_BODY:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return None

    # ---------- routing ----------

    def do_GET(self):
        parts = urllib.parse.urlsplit(self.path)
        path = parts.path
        query = urllib.parse.parse_qs(parts.query)
        if path.startswith("/api/"):
            return self.handle_api_get(path, query)
        return self.serve_static(path)

    def do_POST(self):
        parts = urllib.parse.urlsplit(self.path)
        if not parts.path.startswith("/api/"):
            return self.send_json(404, {"error": "Not found."})
        return self.handle_api_post(parts.path)

    # ---------- api ----------

    def handle_api_get(self, path, query):
        conn = db()
        try:
            status, payload, cookie = api_get_route(conn, path, query, self.headers.get("Cookie"))
            return self.send_json(status, payload, cookie=cookie)
        finally:
            conn.close()

    def handle_api_post(self, path):
        conn = db()
        try:
            body = self.read_json()
            secure = self.headers.get("X-Forwarded-Proto") == "https"
            status, payload, cookie = api_post_route(
                conn, path, body, self.headers.get("Cookie"), secure=secure
            )
            return self.send_json(status, payload, cookie=cookie)
        finally:
            conn.close()

    # ---------- static files ----------

    def serve_static(self, path):
        target, info = static_file(path)
        if target is None:
            return self.send_error(info, "Forbidden" if info == 403 else "Not found")
        ctype = info
        try:
            with open(target, "rb") as f:
                data = f.read()
        except OSError:
            return self.send_error(404, "Not found")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (time.strftime("%H:%M:%S"), fmt % args))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main():
    init_db(reseed_games="--reseed-games" in sys.argv)
    if "--admin-key" in sys.argv:
        print(admin_key())
        return
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print(f"mydelfi store (beta) running -> http://localhost:{PORT} (bound {HOST}:{PORT})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
