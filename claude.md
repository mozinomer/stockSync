Shopify Inventory Sync — Project Plan
Goal
Build an automated system that pulls product data from a public Shopify supplier
(Go 4 Sports Distribution Australia) every 24 hours and syncs it to two
destination Shopify stores, with a dashboard to monitor sync results.
Source: https://go-4-sports-distribution-australia.myshopify.com/collections/all/products.json?page={{page}}
Destinations:

Store 1 — Shopify Basic plan
Store 2 — Shopify Grow plan

What Gets Synced
For every product/variant matched by SKU:

Title
Description (body_html)
Images
Price (with configurable markup per store)
Inventory: available=true → in stock (default qty 25), available=false → out of stock (qty 0)

Products that exist in source but not in destination → created.
Products that disappear from source → flagged in dashboard (not auto-deleted; user decides).
Known Constraint
Shopify's public /products.json endpoint does not expose real stock numbers
(deprecated since Dec 2017). Only the available boolean is available. The
in-stock / out-of-stock approach handles this cleanly.

Stack
LayerToolWhyLanguagePython 3.11Best fit for scraping + API glueScraperrequestsSimple, public endpoint, no authShopify clientGraphQL Admin API (2025-01)REST is legacy; GraphQL has better rate-limit economics for bulk updatesSchedulerGitHub Actions cronFree, zero infra, runs every 24hDatabaseSQLiteSingle file, zero setup, handles this loadDashboard backendFastAPISame Python process, auto-docsDashboard frontendNext.js + Tailwind + shadcn/uiClean modern UI fastDashboard hostingVercel (frontend) + Fly.io or Railway (backend + DB)~$0–5/moAuthSingle-user magic link or passwordOnly the owner uses it

Architecture
┌──────────────────────────┐
│  GitHub Actions (cron)   │  every 24h
│  → runs sync.py          │
└────────────┬─────────────┘
             │
             ▼
   ┌─────────────────────┐
   │  scraper.py         │  pulls all pages from Go 4 Sports
   └─────────┬───────────┘
             │
             ▼
   ┌─────────────────────┐
   │  sync engine        │  diffs source vs each destination
   │  - match by SKU     │  decides: create / update / no-op
   │  - apply markup     │
   └─────────┬───────────┘
             │
       ┌─────┴─────┐
       ▼           ▼
 ┌──────────┐ ┌──────────┐
 │ Store 1  │ │ Store 2  │   GraphQL Admin API
 │ (Basic)  │ │ (Grow)   │   write product/variant/inventory
 └──────────┘ └──────────┘
       │           │
       └─────┬─────┘
             ▼
   ┌─────────────────────┐
   │  SQLite             │  sync_runs, sync_items, errors, sku_map
   └─────────┬───────────┘
             │
             ▼
   ┌─────────────────────┐
   │  FastAPI            │  read-only API for dashboard
   └─────────┬───────────┘
             │
             ▼
   ┌─────────────────────┐
   │  Next.js dashboard  │  user-facing UI
   └─────────────────────┘

Database Schema (SQLite)
sync_runs — one row per cron execution

id, started_at, finished_at, status (running/success/partial/failed), trigger (cron/manual)

sync_items — one row per product per store per run

id, run_id, store_name, source_handle, source_sku, action (created/updated/skipped/error)
old_price, new_price, old_available, new_available, error_message

stores — destination store config

name, domain, location_id, markup, enabled, last_sync_at

sku_map — cache of source SKU → destination product/variant IDs (avoid lookups)

store_name, sku, dest_product_gid, dest_variant_gid, dest_inventory_item_gid, last_seen_at


Dashboard Pages

Overview — last sync time, next scheduled run, per-store status cards, manual "Sync now" button
Sync history — table of last 30 runs, click to drill in
Run detail — every product touched, with diff (price changed, stock changed, etc.)
Errors — filterable list of failed items
Settings — markup per store, enable/disable a store, change in-stock qty default


Build Phases
Phase 1 — Core sync (Day 1)

 Project scaffold + .env config
 scraper.py — paginate Go 4 Sports, normalize products
 shopify_client.py — GraphQL wrapper with rate-limit handling
 sync.py — match by SKU, create/update logic, markup
 SQLite schema + write run results
 Test against ONE destination store with DRY_RUN=true
 Real run against both stores

Phase 2 — Automation (Day 2 morning)

 GitHub Actions workflow, daily cron at chosen UTC time
 Secrets (STORE1_TOKEN, STORE2_TOKEN) in GitHub repo settings
 Slack/email alert on failure (optional)

Phase 3 — Dashboard (Day 2 afternoon → Day 3)

 FastAPI backend with read endpoints + manual trigger endpoint
 Next.js frontend, shadcn/ui components
 Magic-link or password auth
 Deploy: backend to Fly.io, frontend to Vercel
 Point dashboard at the same SQLite (or Turso for cloud SQLite)

Phase 4 — Polish (Day 3 end)

 Image-update toggle (slow/bandwidth-heavy, off by default)
 Price-change log view
 "Products removed from source" report
 README with handoff instructions

Total estimate: 2–3 working days.

Key Decisions Already Made

Match products by SKU — only reliable key. Variants without SKUs are skipped.
Stock value is configurable but defaults to 25 in-stock / 0 out-of-stock.
Markup per store is configurable (e.g. Store 1 = 1.35x, Store 2 = 1.30x).
Images uploaded by URL (Shopify pulls them from source CDN); off by default after first sync to save bandwidth.
Source deletions are not auto-applied — products vanishing from source are flagged in the dashboard for manual review.
Custom App tokens, not OAuth — simpler for a single-owner setup.

Open Questions for User

What price markup do you want per store? (e.g., +35%, +30%, fixed +$10)
What time of day should the cron run? (UTC)
Default in-stock qty when source says available=true — 25 OK, or different?
Auto-create new products from source, or only update existing ones?
When a product disappears from the source, should we mark it out of stock or leave it alone?
Do you want failure alerts via email/Slack/Discord?


Out of Scope (v1)

Order syncing back to Go 4 Sports (this is one-way: catalog → your stores)
Customer or order data
Multi-currency / multi-region pricing
Webhook-based real-time sync (24h cron is the spec)
Auto-deleting products that vanish from source