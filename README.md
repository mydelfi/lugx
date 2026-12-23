# LUGX Store

Practice clone of the LUGX Gaming store: static pages + a tiny Python backend with SQLite.

## Run

```bash
python server.py
```

Then open http://localhost:3000

Requirements: Python 3.10+ only (standard library, no packages to install).

The database (`data/lugx.db`) is created automatically on first run and seeded with
19 real games from `data/seed-games.json`.

## Admin

Sign up on the site, then promote your account:

```bash
python server.py --make-admin you@example.com
```

Re-seed the games catalog from scratch:

```bash
python server.py --reseed-games
```

## Deploy on Render (free)

The repo includes `render.yaml`, so Render can create the service as a Blueprint:

1. Sign in at https://render.com with GitHub.
2. **New +** -> **Blueprint** -> pick the `lugx` repository -> **Apply**.
3. Live at `https://lugx.onrender.com` (or the name Render assigns).

Environment variables:

- `PORT` - set automatically by Render, the server binds `0.0.0.0` when it is present.
- `ADMIN_EMAIL` - comma-separated emails that automatically become admins on sign up / log in.
- `LUGX_DATA_DIR` - optional folder for the SQLite file (defaults to `data/`).

Note: on the free plan the filesystem is temporary, so `data/lugx.db` resets on every
deploy or restart (the games are re-seeded automatically, user accounts are not kept).

## Pages

| Page | What it does |
| --- | --- |
| `index.html` | Home: trending games, most played, categories |
| `our-shop.html` | All games with genre / free-to-play filters and search (`?q=`, `?genre=`, `?free=1`) |
| `product-details.html?id=<slug>` | Game details from the database |
| `contact.html` | Contact page |
| `login.html` | Log in / Sign up |
| `admin.html` | Admin panel (admins only) |
