# Hosting ContextOS Publicly

ContextOS has **three distinct layers**, so each belongs on the right host:

| Layer | Can Google Sites host it? | Recommended public host |
| --- | :---: | --- |
| Public landing page + interactive demo (`site/index.html`) | **Yes (embed / link)** | **GitHub Pages** (free) or **Vercel** (free) |
| Encrypted sync SaaS API + PostgreSQL 17 (`service/`) | No (static only) | **Render / Railway / Fly.io** + managed PostgreSQL 17 |
| Desktop helper, OS launchers, tray & local vault (`contextos.py`, `tray.py`) | No (needs local OS) | Downloadable **Windows / macOS ZIP** (already on GitHub Releases) |

## Option A — Embed in Google Sites (quickest for college demo)
1. Open [sites.google.com](https://sites.google.com/) and create a new site named **ContextOS**.
2. Click **Insert → Embed → Embed code**.
3. Paste the full contents of `site/index.html` and click **Next → Insert**, then resize to full width.
4. Click **Publish** to get a public `sites.google.com/view/...` URL.

*(Alternatively, publish `site/` to GitHub Pages or Vercel first, then use **Insert → Embed → By URL** in Google Sites so updates propagate automatically.)*

## Option B — GitHub Pages (zero extra accounts)
1. Push this branch to GitHub and merge into `main`.
2. In your GitHub repo: **Settings → Pages → Build and deployment → Source: Deploy from a branch**.
3. Select branch `main` and folder `/site`, then click **Save**.
4. Your public demo URL appears at `https://revankarsushant46-cyber.github.io/ContextOS/`.

## Option C — Host the SaaS Sync API (`service/`)
Follow [service/README.md](../service/README.md) with PostgreSQL 17:
- Migrations `001_catalog.sql` and `002_sync.sql` apply automatically via `python manage.py migrate`.
- Expose `/health`, `/v1/snapshots`, `/v1/devices`, `/v1/manifests`, and `/v1/manifests/<uuid>` behind HTTPS.
- Point the desktop CLI at it:
  ```powershell
  $env:CONTEXTOS_SYNC_URL = "https://your-api-host"
  $env:CONTEXTOS_SYNC_TOKEN = "ctx_..."
  python -B cli.py sync push Vigilant --root D:\Dev\ContextOS\demo
  ```
