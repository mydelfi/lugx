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

## Pages

| Page | What it does |
| --- | --- |
| `index.html` | Home: trending games, most played, categories |
| `our-shop.html` | All games with genre / free-to-play filters and search (`?q=`, `?genre=`, `?free=1`) |
| `product-details.html?id=<slug>` | Game details from the database |
| `contact.html` | Contact page |
| `login.html` | Log in / Sign up |
| `admin.html` | Admin panel (admins only) |
