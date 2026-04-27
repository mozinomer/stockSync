import { createClient, type Client } from "@libsql/client";
import path from "node:path";

let _client: Client | null = null;

/**
 * Singleton libsql client.
 *
 *   * Production:  reads ``TURSO_DATABASE_URL`` + ``TURSO_AUTH_TOKEN`` and
 *     connects to Turso.
 *   * Local dev:   if Turso isn't configured, falls back to the local
 *     ``stocksync.db`` file the Python sync writes to. This lets you run
 *     ``npm run dev`` against a freshly-seeded DB without signing up for
 *     anything.
 *
 * Schema is owned by the Python sync engine — we don't run migrations from
 * here. The dashboard only reads sync_runs / sync_items / sku_map and
 * read-modify-writes the ``stores`` table.
 */
export function db(): Client {
  if (_client) return _client;
  const url = process.env.TURSO_DATABASE_URL;
  const authToken = process.env.TURSO_AUTH_TOKEN;
  if (url) {
    _client = createClient({ url, authToken });
    return _client;
  }
  // Local fallback. Resolve relative to the dashboard/ directory so it works
  // from any CWD `next` chooses to run from.
  const localPath =
    process.env.LOCAL_DB_PATH ||
    path.resolve(process.cwd(), "..", "stocksync.db");
  _client = createClient({ url: `file:${localPath}` });
  return _client;
}

// --- Types matching the SQLite schema in stocksync/db.py -------------------

export type SyncRun = {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "success" | "partial" | "failed";
  trigger: "cron" | "manual";
  dry_run: number; // 0/1
};

export type SyncItem = {
  id: number;
  run_id: number;
  store_name: string;
  source_handle: string | null;
  source_sku: string | null;
  action:
    | "created"
    | "updated"
    | "skipped"
    | "removed_from_source"
    | "error";
  old_price: number | null;
  new_price: number | null;
  old_available: number | null; // 0/1
  new_available: number | null; // 0/1
  error_message: string | null;
};

export type Store = {
  name: string;
  domain: string;
  location_id: string;
  markup_pct: number;
  in_stock_qty: number;
  enabled: number; // 0/1
  update_images: number; // 0/1
  last_sync_at: string | null;
};

// --- Query helpers ---------------------------------------------------------

export async function listStores(): Promise<Store[]> {
  const r = await db().execute("SELECT * FROM stores ORDER BY name");
  return r.rows as unknown as Store[];
}

export async function listRecentRuns(limit = 30): Promise<SyncRun[]> {
  const r = await db().execute({
    sql: "SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?",
    args: [limit],
  });
  return r.rows as unknown as SyncRun[];
}

export async function getRun(id: number): Promise<SyncRun | null> {
  const r = await db().execute({
    sql: "SELECT * FROM sync_runs WHERE id = ?",
    args: [id],
  });
  return (r.rows[0] as unknown as SyncRun) ?? null;
}

export async function listRunItems(
  runId: number,
  filter?: { action?: string; store?: string }
): Promise<SyncItem[]> {
  const wheres = ["run_id = ?"];
  const args: (string | number)[] = [runId];
  if (filter?.action) {
    wheres.push("action = ?");
    args.push(filter.action);
  }
  if (filter?.store) {
    wheres.push("store_name = ?");
    args.push(filter.store);
  }
  const r = await db().execute({
    sql: `SELECT * FROM sync_items WHERE ${wheres.join(" AND ")} ORDER BY id`,
    args,
  });
  return r.rows as unknown as SyncItem[];
}

export async function listRecentRemoved(limit = 200): Promise<
  (SyncItem & { run_started_at: string })[]
> {
  // Most recent removal per (store, sku) only — older duplicates would
  // clutter the report once a SKU has been gone for a while.
  const r = await db().execute({
    sql: `
      SELECT i.*, r.started_at AS run_started_at
        FROM sync_items i
        JOIN sync_runs r ON r.id = i.run_id
       WHERE i.action = 'removed_from_source'
         AND i.id IN (
           SELECT MAX(id) FROM sync_items
            WHERE action = 'removed_from_source'
            GROUP BY store_name, source_sku
         )
       ORDER BY i.id DESC
       LIMIT ?
    `,
    args: [limit],
  });
  return r.rows as unknown as (SyncItem & { run_started_at: string })[];
}

export async function listRecentErrors(limit = 100): Promise<
  (SyncItem & { run_started_at: string })[]
> {
  const r = await db().execute({
    sql: `
      SELECT i.*, r.started_at AS run_started_at
        FROM sync_items i
        JOIN sync_runs r ON r.id = i.run_id
       WHERE i.action = 'error'
       ORDER BY i.id DESC
       LIMIT ?
    `,
    args: [limit],
  });
  return r.rows as unknown as (SyncItem & { run_started_at: string })[];
}

export async function countItemsByAction(
  runId: number
): Promise<Record<string, number>> {
  const r = await db().execute({
    sql: "SELECT action, COUNT(*) AS n FROM sync_items WHERE run_id = ? GROUP BY action",
    args: [runId],
  });
  const out: Record<string, number> = {};
  for (const row of r.rows) {
    out[row.action as string] = Number(row.n);
  }
  return out;
}

export async function updateStore(
  name: string,
  patch: Partial<
    Pick<Store, "markup_pct" | "in_stock_qty" | "enabled" | "update_images">
  >
): Promise<void> {
  const sets: string[] = [];
  const args: (string | number)[] = [];
  if (patch.markup_pct !== undefined) {
    sets.push("markup_pct = ?");
    args.push(patch.markup_pct);
  }
  if (patch.in_stock_qty !== undefined) {
    sets.push("in_stock_qty = ?");
    args.push(patch.in_stock_qty);
  }
  if (patch.enabled !== undefined) {
    sets.push("enabled = ?");
    args.push(patch.enabled);
  }
  if (patch.update_images !== undefined) {
    sets.push("update_images = ?");
    args.push(patch.update_images);
  }
  if (!sets.length) return;
  args.push(name);
  await db().execute({
    sql: `UPDATE stores SET ${sets.join(", ")} WHERE name = ?`,
    args,
  });
}
