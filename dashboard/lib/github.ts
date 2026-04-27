/**
 * GitHub API wrapper. The dashboard uses this for two things:
 *
 *   1. workflow_dispatch — triggers an on-demand sync run.
 *   2. Repo variables read/write — toggles SYNC_ENABLED + SYNC_HOUR_UTC,
 *      which the cron's gate job reads to decide whether to actually run.
 *
 * Auth: a fine-grained PAT (`GITHUB_TOKEN`) scoped to this single repo with
 *   - Actions: Read+Write
 *   - Variables: Read+Write
 *   - Metadata: Read
 */

const API = "https://api.github.com";

function env(name: string): string {
  const v = process.env[name];
  if (!v) throw new Error(`${name} is not set on the server.`);
  return v;
}

function repo() {
  return {
    owner: env("GITHUB_OWNER"),
    repo: env("GITHUB_REPO"),
    workflow: env("GITHUB_WORKFLOW_FILE"),
    ref: process.env.GITHUB_REF || "main",
  };
}

export function githubConfigured(): boolean {
  return !!(
    process.env.GITHUB_TOKEN &&
    process.env.GITHUB_OWNER &&
    process.env.GITHUB_REPO &&
    process.env.GITHUB_WORKFLOW_FILE
  );
}

async function ghFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${env("GITHUB_TOKEN")}`);
  headers.set("Accept", "application/vnd.github+json");
  headers.set("X-GitHub-Api-Version", "2022-11-28");
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return fetch(`${API}${path}`, { ...init, headers, cache: "no-store" });
}

// --- workflow_dispatch -----------------------------------------------------

export type SyncNowOptions = {
  dryRun: boolean;
  store: "all" | "store1" | "store2";
};

export async function triggerSyncNow(opts: SyncNowOptions): Promise<void> {
  const { owner, repo: r, workflow, ref } = repo();
  const res = await ghFetch(
    `/repos/${owner}/${r}/actions/workflows/${workflow}/dispatches`,
    {
      method: "POST",
      body: JSON.stringify({
        ref,
        inputs: {
          dry_run: String(opts.dryRun),
          store: opts.store,
        },
      }),
    }
  );
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`workflow_dispatch failed: ${res.status} ${body}`);
  }
}

// --- repo variables --------------------------------------------------------

export type ScheduleState = {
  enabled: boolean;
  hourUtc: number | null;
};

async function getVariable(name: string): Promise<string | null> {
  const { owner, repo: r } = repo();
  const res = await ghFetch(
    `/repos/${owner}/${r}/actions/variables/${name}`
  );
  if (res.status === 404) return null;
  if (!res.ok) {
    throw new Error(`get variable ${name} failed: ${res.status}`);
  }
  const json = (await res.json()) as { value: string };
  return json.value;
}

async function setVariable(name: string, value: string): Promise<void> {
  const { owner, repo: r } = repo();
  // Try update first; create on 404.
  const upd = await ghFetch(
    `/repos/${owner}/${r}/actions/variables/${name}`,
    { method: "PATCH", body: JSON.stringify({ name, value }) }
  );
  if (upd.ok) return;
  if (upd.status !== 404) {
    throw new Error(`update variable ${name} failed: ${upd.status} ${await upd.text()}`);
  }
  const cre = await ghFetch(
    `/repos/${owner}/${r}/actions/variables`,
    { method: "POST", body: JSON.stringify({ name, value }) }
  );
  if (!cre.ok) {
    throw new Error(`create variable ${name} failed: ${cre.status} ${await cre.text()}`);
  }
}

export async function getSchedule(): Promise<ScheduleState> {
  const [enabled, hour] = await Promise.all([
    getVariable("SYNC_ENABLED"),
    getVariable("SYNC_HOUR_UTC"),
  ]);
  const hourNum = hour !== null && hour !== "" ? Number(hour) : null;
  return {
    enabled: enabled === "true",
    hourUtc: hourNum !== null && Number.isFinite(hourNum) ? hourNum : null,
  };
}

export async function setSchedule(state: ScheduleState): Promise<void> {
  const tasks: Promise<void>[] = [
    setVariable("SYNC_ENABLED", state.enabled ? "true" : "false"),
  ];
  if (state.hourUtc !== null) {
    if (state.hourUtc < 0 || state.hourUtc > 23 || !Number.isInteger(state.hourUtc)) {
      throw new Error("hourUtc must be an integer 0–23");
    }
    tasks.push(setVariable("SYNC_HOUR_UTC", String(state.hourUtc)));
  }
  await Promise.all(tasks);
}

// --- workflow run lookup (used for "is a sync running?" indicator) --------

export type WorkflowRun = {
  id: number;
  status: string;
  conclusion: string | null;
  created_at: string;
  html_url: string;
  event: string;
};

export async function listRecentWorkflowRuns(
  limit = 5
): Promise<WorkflowRun[]> {
  const { owner, repo: r, workflow } = repo();
  const res = await ghFetch(
    `/repos/${owner}/${r}/actions/workflows/${workflow}/runs?per_page=${limit}`
  );
  if (!res.ok) return [];
  const json = (await res.json()) as { workflow_runs?: WorkflowRun[] };
  return json.workflow_runs ?? [];
}
