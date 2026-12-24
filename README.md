# LUGX Store

Practice clone of the LUGX Gaming store: static pages + a tiny Python backend with SQLite.

## Run

```bash
python server.py
```

Then open http://localhost:3000

Requirements: Python 3.10+ only (standard library, no packages to install).

The database (`data/lugx.db`) is created automatically on first run and seeded with
the Steam deals catalog from `data/seed-games.json` (prices for the Egyptian region).

## Catalog refresh

`data/seed-games.json` is generated from Steam deals. To refresh prices, drop deals
that ended and add new popular discounted games:

```bash
python refresh_catalog.py
```

It is safe to run repeatedly and does not touch user accounts.

### Auto-refresh with GitHub Actions

`.github/workflows/refresh-catalog.yml` runs `refresh_catalog.py` every day at 03:00 UTC
(05:00 Cairo) and on demand from the repo **Actions** tab. When the catalog changes it
commits the new `data/seed-games.json` / `images/games` and, if the repository secret
`PA_TOKEN` is set, uploads the changed files to PythonAnywhere and reloads the live app
using `sync_pa.py`.

To enable the live sync, add a repository secret:

1. Create an API token at https://www.pythonanywhere.com/user/mydelfi/account/ (API token tab)
2. GitHub repo -> Settings -> Secrets and variables -> Actions -> New repository secret
3. Name: `PA_TOKEN`, Value: the token

Without the secret the workflow still keeps the GitHub repo catalog fresh; the live site
just waits for the next manual sync:

```bash
PA_TOKEN=... python sync_pa.py --from HEAD~1 --to HEAD
```

The catalog caps at 150 deals: each run refreshes prices, drops deals that ended and fills
free slots with new popular discounts. Run it sooner from **Actions -> Refresh Steam deals
catalog -> Run workflow**.

## Admin

Sign up on the site, then promote your account:

```bash
python server.py --make-admin you@example.com
```

Re-seed the games catalog from scratch:

```bash
python server.py --reseed-games
```

## Deploy on PythonAnywhere (free, no credit card)

`wsgi.py` is the WSGI entry point (same routes as `server.py`).

1. Create a free account at https://www.pythonanywhere.com
2. In a Bash console: `git clone https://github.com/mydelfi/lugx.git`
3. Web tab -> Add a new web app -> Manual configuration -> pick a Python 3 version.
4. Edit the WSGI configuration file:

       import os, sys
       os.environ["ADMIN_EMAIL"] = "you@example.com"
       sys.path.insert(0, "/home/USERNAME/lugx")
       from wsgi import application

5. Reload the web app -> `https://USERNAME.pythonanywhere.com`

## Deploy on Render

The repo includes `render.yaml` (Blueprint). Note: Render now asks for payment
information even on the free plan.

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
| `our-shop.html` | All games with genre filters and search (`?q=`, `?genre=`) |
| `product-details.html?id=<slug>` | Game details from the database |
| `contact.html` | Contact page |
| `login.html` | Log in / Sign up |
| `admin.html` | Admin panel (admins only) |
