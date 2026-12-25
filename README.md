# mydelfi store (beta)

Gaming deals store: static pages + a tiny Python backend with SQLite.
Every game lists Steam, Epic Games and GOG offers in **USD**; cards show the cheapest
price across platforms and the game page lists each platform's offer and link.

## Run

```bash
python server.py
```

Then open http://localhost:3001

Requirements: Python 3.10+ only (standard library, no packages to install).

The database (`data/lugx.db`) is created automatically on first run and seeded with
the catalog from `data/seed-games.json`. Multi-platform offer end dates are fetched
from the Steam store pages and the Epic Games Store, and prices come from Steam, Epic
Games and GOG.

## Catalog refresh

```bash
python refresh_catalog.py
```

What a run does:

- refreshes Steam prices and offer end dates for the current catalog
- looks up every Steam game on Epic Games and adds the Epic offer when it is discounted
- fills free slots with new Steam deals and Epic-only deals (Epic deals are only added
  when discounted by at least 30% from a base price of $19.99 or more)
- scans the GOG discounted catalog (USD), attaches the GOG offer to matching games and
  adds popular GOG-only deals (at least 50% off from $9.99, 100+ reviews)
- adds GOG "free for a limited time" giveaways as 100% off offers with their end date

Flags: `--no-epic`, `--no-gog` (Steam only), `--max N`, `--epic-extra N`,
`--epic-pages N`, `--gog-extra N`.
It is safe to run repeatedly.

### Auto-refresh with GitHub Actions

`.github/workflows/refresh-catalog.yml` runs `refresh_catalog.py` every day at 03:00 UTC
(05:00 Cairo) and on demand from the repo **Actions** tab. When the catalog changes it
commits the new `data/seed-games.json` / `images/games` and, if the repository secret
`PA_TOKEN` is set, uploads the changed files to PythonAnywhere and reloads the live app
using `sync_pa.py`.

## Admin

Open `admin.html` and enter the admin key. The key is read from the `ADMIN_KEY`
environment variable, else from `data/admin_key.txt` (created automatically on first
run). Print it with:

```bash
python server.py --admin-key
```

From the admin panel you can see online users right now, visitors today / total, add a
new game (saved to `data/custom-games.json` + `images/games/`) and delete games.
Custom games survive catalog refreshes.

Re-seed the games catalog from scratch:

```bash
python server.py --reseed-games
```

## Pages

| Page | What it does |
| --- | --- |
| `index.html` | Home: trending games, most played, categories, About Me / Support Me / Contact cards |
| `our-shop.html` | All games with genre filters and search (`?q=`, `?genre=`) |
| `product-details.html?id=<slug>` | Game details: cheapest price, offer end date, per-platform offers and links |
| `about.html` | About the developer + link to the live portfolio |
| `contact.html` | Contact page |
| `admin.html` | Admin panel (admin key) |

All pages have a light/dark theme toggle (saved in `localStorage` under `mydelfi-theme`).
There is no public login or sign-up.

## Deploy on PythonAnywhere

`wsgi.py` is the WSGI entry point (same routes as `server.py`).

1. Create a free account at https://www.pythonanywhere.com
2. In a Bash console: `git clone https://github.com/mydelfi/lugx.git`
3. Web tab -> Add a new web app -> Manual configuration -> pick a Python 3 version.
4. Edit the WSGI configuration file:

       import os, sys
       sys.path.insert(0, "/home/USERNAME/lugx")
       from wsgi import application

5. Reload the web app -> `https://USERNAME.pythonanywhere.com`

Environment variables: `ADMIN_KEY`, `PORT`, `LUGX_DATA_DIR` (optional, defaults to `data/`).
