# StockSync

Pulls product data from the Go 4 Sports Distribution Australia public catalog and syncs it to two destination Shopify stores. See `CLAUDE.md` for the full project spec.

Phase 1 (core sync engine), Phase 2 (GitHub Actions cron), and Phase 3 (Next.js dashboard) are built.

```
stockSync/
├── stocksync/        # Python sync engine (Phase 1)
├── tests/
├── .github/workflows/sync.yml   # Hourly cron (Phase 2)
└── dashboard/        # Next.js dashboard (Phase 3)
```

## Local setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -e ".[dev]"
cp .env.example .env             # then fill in real values
```

## Run

```bash
# Dry run against both stores (writes SQLite log, no Shopify writes)
python -m stocksync sync --dry-run --store all

# Real run, one store
python -m stocksync sync --store store1

# Real run, both stores
python -m stocksync sync --store all
```

## Test

```bash
pytest
```

## What it does

1. Paginates `SOURCE_URL` until it runs out of products.
2. For each enabled store in the `stores` SQLite table:
   - Looks up each source SKU in `sku_map`; if missing, queries Shopify by SKU.
   - If still missing, **creates** the product in the destination.
   - Otherwise, diffs price + availability and updates only what changed.
   - Any SKU previously seen but missing from this run's source is set to qty=0 and flagged `removed_from_source` (never auto-deleted).
3. All actions are logged to `sync_runs` / `sync_items`.

## Configuration knobs (per store, stored in DB)

- `markup_pct` — float. `0.0` = pass-through source price (default). `0.35` = +35%.
- `in_stock_qty` — int. Quantity to set when source says `available=true` (default 25).
- `enabled` — 0/1. Skip a store without removing it.

These are seeded from `.env` on first run; afterwards edit them directly in SQLite (`sqlite3 stocksync.db "UPDATE stores SET markup_pct=0.35 WHERE name='store1';"`) or via the dashboard once Phase 3 lands.

---

## Phase 2: GitHub Actions automation

The workflow at `.github/workflows/sync.yml` runs every hour at `:00 UTC`. A "gate" job decides whether the actual sync runs, based on **GitHub repo variables** you control from the GitHub UI. The cron is **disabled by default** — until you set `SYNC_ENABLED=true`, every hourly tick is a no-op.

### One-time GitHub setup

1. **Push the repo to GitHub.**
2. Go to **Settings → Secrets and variables → Actions → Secrets** and add:
   - `STORE1_DOMAIN` — e.g. `your-store-1.myshopify.com`
   - `STORE1_TOKEN` — Shopify Admin API token, starts with `shpat_`
   - `STORE1_LOCATION_ID` — e.g. `gid://shopify/Location/12345678`
   - `STORE2_DOMAIN`, `STORE2_TOKEN`, `STORE2_LOCATION_ID` — same shape
3. Switch to the **Variables** tab on the same page. These are *not* secrets and can be edited any time without code changes:
   - `SYNC_ENABLED` — `true` to enable the cron, `false` (or unset) to keep it off.
   - `SYNC_HOUR_UTC` — integer `0`–`23`. The single hour each day the sync should fire (e.g. `16` = 16:00 UTC = 02:00 AEST next day).
   - Optional: `SOURCE_URL`, `SHOPIFY_API_VERSION` (defaults are fine for now).

### How to find your Shopify Location GID

In each store's admin, install the GraphiQL app and run:

```graphql
{ locations(first: 5) { edges { node { id name } } } }
```

Copy the `id` field for the location you want to write inventory to.

### Manual run from the GitHub UI

Go to **Actions → stocksync → Run workflow**. You can choose:
- `dry_run` — defaults to `true`. Toggle off for a real write.
- `store` — `all`, `store1`, or `store2`.

Manual runs **bypass the schedule gate** so they fire regardless of `SYNC_ENABLED` / `SYNC_HOUR_UTC`. Use this for the first real run before enabling the cron.

### How the schedule works

The workflow runs **every hour** but the `gate` job exits early unless:
- `SYNC_ENABLED == "true"`, AND
- The current UTC hour matches `SYNC_HOUR_UTC`.

This lets you change the schedule from the GitHub web UI (or in Phase 3, the dashboard) without editing or re-deploying any code.

### Failure alerts

GitHub automatically emails the repo owner when a workflow run fails. Check **Settings → Notifications** in your GitHub account to confirm "Actions" emails are enabled.

### State between runs

Each run restores `stocksync.db` from the GitHub Actions cache (key prefix `stocksync-db-`) and saves a fresh copy after running. The DB is also uploaded as an artifact (`stocksync-db-<run_id>`, 14-day retention) so you can download it from the run page and inspect with `sqlite3` while the dashboard isn't built yet.

If the cache is evicted (>7 days idle), the next run rebuilds the SKU map from scratch — slower (one Shopify GraphQL query per source SKU) but correct.

### Recommended rollout

1. Add the secrets, but leave `SYNC_ENABLED` unset.
2. Trigger a manual `workflow_dispatch` with `dry_run=true, store=all`. Inspect the run log + downloaded artifact DB to confirm everything talks to Shopify.
3. Trigger a manual run with `dry_run=false, store=store1`. This will create the full ~11k catalog in store1. Spot-check products in Shopify admin.
4. Repeat for `store2`.
5. Set `SYNC_ENABLED=true` and `SYNC_HOUR_UTC=<your hour>` to turn on the daily cron.

---

## Phase 3: Dashboard

Next.js + Tailwind + shadcn-style components in `dashboard/`. Reads sync state from Turso (cloud SQLite) and proxies "Sync now" / schedule changes to GitHub via the Actions API.

### Pages

- **/** Overview — last sync, schedule status, per-store cards, "Sync now" button
- **/runs** — last 30 sync runs
- **/runs/[id]** — every product touched in a run with price/stock diffs, filterable
- **/errors** — last 100 failed items
- **/settings** — per-store markup / in-stock-qty / enabled, plus the cron schedule

### One-time setup

#### 1. Move the database to Turso

The dashboard and the cron both need to read/write the same DB. Free tier is generous.

```bash
# Sign up at https://turso.tech, then:
turso db create stocksync
turso db show stocksync --url       # → libsql://stocksync-yourname.turso.io
turso db tokens create stocksync    # → eyJhbGciOi...
```

Add both to:
- Local `.env`: `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`
- GitHub repo Secrets: `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`
- Vercel project env vars (next step): same two

The Python sync engine auto-detects them — when both are set, `db.py` opens an embedded libsql replica and pushes writes to Turso at the end of each run via `conn.sync()`.

#### 2. Create a fine-grained GitHub PAT for the dashboard

The dashboard needs to trigger workflow runs and read/write `SYNC_ENABLED` / `SYNC_HOUR_UTC`. Create a token at https://github.com/settings/personal-access-tokens scoped to **only this repo** with:

- **Actions**: Read and write
- **Variables**: Read and write
- **Metadata**: Read

Save the token; you'll paste it into Vercel env vars.

#### 3. Deploy the dashboard to Vercel

```bash
cd dashboard
npm install
npm run build   # sanity-check locally
```

In Vercel:
1. **Import project** → point at the `dashboard/` subdirectory of this repo (set "Root Directory" to `dashboard` in the import settings).
2. Add **Environment Variables**:

   | Name                   | Value                                    |
   | ---------------------- | ---------------------------------------- |
   | `TURSO_DATABASE_URL`   | `libsql://stocksync-yourname.turso.io`   |
   | `TURSO_AUTH_TOKEN`     | `eyJ...`                                 |
   | `DASHBOARD_PASSWORD`   | the password you'll log in with          |
   | `JWT_SECRET`           | 64 random hex chars (command below)      |
   | `GITHUB_TOKEN`         | the fine-grained PAT from step 2         |
   | `GITHUB_OWNER`         | your GitHub username or org              |
   | `GITHUB_REPO`          | `stockSync`                              |
   | `GITHUB_WORKFLOW_FILE` | `sync.yml`                               |
   | `GITHUB_REF`           | `main`                                   |

   Generate `JWT_SECRET`:
   ```bash
   node -e "console.log(require('crypto').randomBytes(32).toString('hex'))"
   ```

3. **Deploy.** First load shows the login page; sign in with `DASHBOARD_PASSWORD`.

### Local dashboard dev

```bash
cd dashboard
cp .env.example .env.local   # fill in real values
npm install
npm run dev                  # http://localhost:3000
```

You don't need the cron to be running — local dev can read directly from Turso.

### What the dashboard does NOT do

- Run syncs itself. It always delegates to GitHub Actions via `workflow_dispatch`.
- Edit secrets. Tokens, domains, and location IDs live in GitHub Secrets / Vercel env vars and are intentionally not shown or editable from the UI.
- Auto-delete products from destinations. Removed-from-source items are flagged with action `removed_from_source` and the destination quantity is set to 0; deletion stays manual.
