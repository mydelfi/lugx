"""LUGX store - tiny backend + static server (Python stdlib only).

Local run:  python server.py   ->  http://localhost:3000
WSGI host:  wsgi.py exposes `application` (see wsgi.py)
"""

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
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("LUGX_DATA_DIR") or os.path.join(ROOT, "data")
DB_PATH = os.path.join(DATA_DIR, "lugx.db")
SEED_PATH = os.path.join(ROOT, "data", "seed-games.json")
PORT = int(os.environ.get("PORT", "3000"))
HOST = os.environ.get("HOST") or ("0.0.0.0" if "PORT" in os.environ else "127.0.0.1")

SESSION_COOKIE = "lugx_session"
SESSION_TTL = 7 * 24 * 60 * 60  # 7 days
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_JSON_BODY = 16384


# --------------------------------------------------------------------------
# database
# --------------------------------------------------------------------------

def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(reseed_games=False):
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT NOT NULL,
            email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            is_admin      INTEGER NOT NULL DEFAULT 0,
            created_at    TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token      TEXT PRIMARY KEY,
            user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        );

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
            sort          INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS meta (
            key   TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )

    user_cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
    if "is_admin" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")

    seed_hash = None
    if os.path.exists(SEED_PATH):
        with open(SEED_PATH, "rb") as fh:
            seed_hash = hashlib.sha256(fh.read()).hexdigest()
    row = conn.execute("SELECT value FROM meta WHERE key = 'seed_hash'").fetchone()
    stored_hash = row["value"] if row else None
    count = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]

    # the catalog is a mirror of Steam deals, so re-seed whenever seed-games.json changes
    if seed_hash and (reseed_games or count == 0 or stored_hash != seed_hash):
        seed = json.load(open(SEED_PATH, encoding="utf-8"))
        conn.execute("DELETE FROM games")
        conn.executemany(
            """INSERT INTO games (slug, steam_appid, title, banner_title, genre,
                   price_old, price_new, discount, is_free, card_image, most_image,
                   product_image, description, developer, publisher, release_date,
                   platforms, rating, tags, featured, top_played, sort)
               VALUES (:slug, :steam_appid, :title, :banner_title, :genre,
                   :price_old, :price_new, :discount, :is_free, :card_image, :most_image,
                   :product_image, :description, :developer, :publisher, :release_date,
                   :platforms, :rating, :tags, :featured, :top_played, :sort)""",
            seed,
        )
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('seed_hash', ?)", (seed_hash,))
        print(f"seeded {len(seed)} games")
    conn.commit()
    conn.close()


# --------------------------------------------------------------------------
# auth helpers
# --------------------------------------------------------------------------

def admin_emails():
    return {e.strip().lower() for e in os.environ.get("ADMIN_EMAIL", "").split(",") if e.strip()}


def hash_password(password):
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=64)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password, stored):
    try:
        algo, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=16384, r=8, p=1, dklen=64
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def start_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
        (token, user_id, int(time.time()) + SESSION_TTL),
    )
    return token


def current_user(conn, cookie_header):
    token = None
    if cookie_header:
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(cookie_header)
        except http.cookies.CookieError:
            jar = {}
        if SESSION_COOKIE in jar:
            token = jar[SESSION_COOKIE].value
    if not token:
        return None, None
    row = conn.execute(
        """SELECT u.id, u.name, u.email, u.is_admin, s.token
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token = ? AND s.expires_at > ?""",
        (token, int(time.time())),
    ).fetchone()
    if not row:
        return None, None
    return (
        {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "isAdmin": bool(row["is_admin"]),
        },
        row["token"],
    )


def session_cookie_value(token, max_age=SESSION_TTL, secure=False):
    sec = "; Secure" if secure else ""
    return f"{SESSION_COOKIE}={token}; HttpOnly; Path=/; SameSite=Lax{sec}; Max-Age={max_age}"


# --------------------------------------------------------------------------
# game helpers
# --------------------------------------------------------------------------

def game_public(row):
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
    }


# --------------------------------------------------------------------------
# API routes - transport agnostic (used by server.py and wsgi.py)
# Each route returns (status, payload_dict, cookie_header_or_None)
# --------------------------------------------------------------------------

def api_games(conn, query):
    def arg(name):
        return (query.get(name) or [""])[0].strip()

    q = arg("q")
    genre = arg("genre")
    free = arg("free") == "1"
    featured = arg("featured") == "1"
    top = arg("top") == "1"

    where, args = [], []
    if featured:
        where.append("featured = 1")
    elif top:
        where.append("top_played = 1")
    else:
        if q:
            like = f"%{q}%"
            where.append("(title LIKE ? OR genre LIKE ? OR tags LIKE ? OR description LIKE ?)")
            args += [like, like, like, like]
        if genre:
            where.append("genre = ? COLLATE NOCASE")
            args.append(genre)
        if free:
            where.append("is_free = 1")

    sql = "SELECT * FROM games"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY sort ASC"
    rows = conn.execute(sql, args).fetchall()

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


def api_get_route(conn, path, query, cookie_header):
    if path == "/api/auth/me":
        user, _ = current_user(conn, cookie_header)
        return 200, {"user": user}, None

    if path == "/api/stats":
        games = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
        users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        return 200, {"games": games, "users": users}, None

    if path == "/api/games":
        return api_games(conn, query)

    if path.startswith("/api/games/"):
        slug = urllib.parse.unquote(path[len("/api/games/"):])
        row = conn.execute("SELECT * FROM games WHERE slug = ?", (slug,)).fetchone()
        if not row:
            return 404, {"error": "Game not found."}, None
        return 200, {"game": game_public(row)}, None

    if path == "/api/admin/overview":
        user, _ = current_user(conn, cookie_header)
        if not user:
            return 401, {"error": "Please sign in first."}, None
        if not user["isAdmin"]:
            return 403, {"error": "Admins only."}, None
        users = [
            {
                "id": r["id"],
                "name": r["name"],
                "email": r["email"],
                "isAdmin": bool(r["is_admin"]),
                "createdAt": r["created_at"],
            }
            for r in conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
        ]
        games = [
            game_public(r)
            for r in conn.execute("SELECT * FROM games ORDER BY sort ASC, id ASC").fetchall()
        ]
        return (
            200,
            {
                "me": user["id"],
                "stats": {
                    "games": len(games),
                    "users": len(users),
                    "admins": sum(1 for u in users if u["isAdmin"]),
                },
                "users": users,
                "games": games,
            },
            None,
        )

    return 404, {"error": "Not found."}, None


def api_post_route(conn, path, body, cookie_header, secure=False):
    if path == "/api/auth/logout":
        _, token = current_user(conn, cookie_header)
        if token:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
        return 200, {"ok": True}, session_cookie_value("", max_age=0, secure=secure)

    if body is None:
        return 400, {"error": "Invalid request."}, None

    if path.startswith("/api/admin/"):
        user, _ = current_user(conn, cookie_header)
        if not user:
            return 401, {"error": "Please sign in first."}, None
        if not user["isAdmin"]:
            return 403, {"error": "Admins only."}, None

        if path == "/api/admin/users/role":
            try:
                target_id = int(body.get("id"))
            except (TypeError, ValueError):
                return 400, {"error": "Invalid user."}, None
            make_admin = bool(body.get("isAdmin"))
            target = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            if not target:
                return 404, {"error": "User not found."}, None
            if target_id == user["id"]:
                return 400, {"error": "You cannot change your own admin role."}, None
            conn.execute(
                "UPDATE users SET is_admin = ? WHERE id = ?",
                (1 if make_admin else 0, target_id),
            )
            conn.commit()
            return (
                200,
                {
                    "user": {
                        "id": target["id"],
                        "name": target["name"],
                        "email": target["email"],
                        "isAdmin": make_admin,
                        "createdAt": target["created_at"],
                    }
                },
                None,
            )

        if path == "/api/admin/games/delete":
            try:
                game_id = int(body.get("id"))
            except (TypeError, ValueError):
                return 400, {"error": "Invalid game."}, None
            row = conn.execute("SELECT id FROM games WHERE id = ?", (game_id,)).fetchone()
            if not row:
                return 404, {"error": "Game not found."}, None
            conn.execute("DELETE FROM games WHERE id = ?", (game_id,))
            conn.commit()
            return 200, {"ok": True, "id": game_id}, None

        return 404, {"error": "Not found."}, None

    if path == "/api/auth/signup":
        name = str(body.get("name") or "").strip()
        email = str(body.get("email") or "").strip().lower()
        password = str(body.get("password") or "")

        if len(name) < 2 or len(name) > 60:
            return 400, {"error": "Please enter your name (2-60 characters)."}, None
        if not EMAIL_RE.match(email):
            return 400, {"error": "Please enter a valid email address."}, None
        if len(password) < 6:
            return 400, {"error": "Password must be at least 6 characters."}, None

        exists = conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone()
        if exists:
            return 409, {"error": "An account with this email already exists."}, None

        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, hash_password(password)),
        )
        user_id = cur.lastrowid
        is_admin = email in admin_emails()
        if is_admin:
            conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (user_id,))
        token = start_session(conn, user_id)
        conn.commit()
        return (
            201,
            {"user": {"id": user_id, "name": name, "email": email, "isAdmin": is_admin}},
            session_cookie_value(token, secure=secure),
        )

    if path == "/api/auth/login":
        email = str(body.get("email") or "").strip().lower()
        password = str(body.get("password") or "")
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return 401, {"error": "Incorrect email or password."}, None
        is_admin = bool(row["is_admin"]) or email in admin_emails()
        if is_admin and not row["is_admin"]:
            conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (row["id"],))
        token = start_session(conn, row["id"])
        conn.commit()
        return (
            200,
            {
                "user": {
                    "id": row["id"],
                    "name": row["name"],
                    "email": email,
                    "isAdmin": is_admin,
                }
            },
            session_cookie_value(token, secure=secure),
        )

    return 404, {"error": "Not found."}, None


# --------------------------------------------------------------------------
# static files helper (shared by server.py and wsgi.py)
# Blocks hidden files and the database / python sources.
# --------------------------------------------------------------------------

BLOCKED_SUFFIXES = (".py", ".db", ".db-wal", ".db-shm")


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

    ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
    if ctype in ("text/html", "text/css", "text/javascript", "application/javascript", "application/json", "image/svg+xml"):
        ctype += "; charset=utf-8"
    return target, ctype


# --------------------------------------------------------------------------
# local HTTP handler
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "LugxServer/1.0"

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

    def session_cookie(self, token, max_age=SESSION_TTL):
        secure = self.headers.get("X-Forwarded-Proto") == "https"
        return session_cookie_value(token, max_age=max_age, secure=secure)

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

def make_admin(email):
    conn = db()
    try:
        row = conn.execute(
            "SELECT id, name, email FROM users WHERE email = ?", (email.strip().lower(),)
        ).fetchone()
        if not row:
            print(f"no account found with email: {email}")
            print("sign up on the site first, then run this command again")
            return False
        conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (row["id"],))
        conn.commit()
        print(f"admin enabled -> {row['name']} <{row['email']}>")
        return True
    finally:
        conn.close()


def main():
    init_db(reseed_games="--reseed-games" in sys.argv)
    if "--make-admin" in sys.argv:
        i = sys.argv.index("--make-admin")
        email = sys.argv[i + 1] if i + 1 < len(sys.argv) else ""
        if not email or email.startswith("--"):
            print("usage: python server.py --make-admin you@example.com")
            return
        make_admin(email)
        return
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print(f"LUGX store running -> http://localhost:{PORT} (bound {HOST}:{PORT})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
