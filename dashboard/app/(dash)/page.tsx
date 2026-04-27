import Link from "next/link";
import { revalidatePath } from "next/cache";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { listRecentRuns, listStores } from "@/lib/db";
import { getSchedule, listRecentWorkflowRuns, triggerSyncNow } from "@/lib/github";
import { fmtDateTime, fmtRelative } from "@/lib/utils";

export const dynamic = "force-dynamic";

function statusBadge(status: string) {
  switch (status) {
    case "success":
      return <Badge variant="success">success</Badge>;
    case "partial":
      return <Badge variant="warning">partial</Badge>;
    case "failed":
      return <Badge variant="destructive">failed</Badge>;
    case "running":
      return <Badge variant="secondary">running</Badge>;
    default:
      return <Badge variant="outline">{status}</Badge>;
  }
}

export default async function OverviewPage() {
  const [stores, runs, schedule, ghRuns] = await Promise.all([
    listStores(),
    listRecentRuns(5),
    getSchedule().catch(() => null),
    listRecentWorkflowRuns(3).catch(() => []),
  ]);
  const lastRun = runs[0] ?? null;
  const inFlight = ghRuns.find((r) => r.status === "in_progress" || r.status === "queued");

  async function syncNow(formData: FormData) {
    "use server";
    const dryRun = formData.get("dry_run") === "true";
    const store = (formData.get("store") as "all" | "store1" | "store2") || "all";
    await triggerSyncNow({ dryRun, store });
    revalidatePath("/");
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold">Overview</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Last sync, scheduled runs, and per-store status.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card>
          <CardHeader>
            <CardDescription>Last sync</CardDescription>
            <CardTitle className="text-base">
              {lastRun ? fmtRelative(lastRun.finished_at ?? lastRun.started_at) : "never"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {lastRun ? (
              <div className="flex items-center justify-between">
                <span className="text-xs text-muted-foreground">
                  {fmtDateTime(lastRun.finished_at ?? lastRun.started_at)}
                </span>
                {statusBadge(lastRun.status)}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">
                The cron hasn't run yet.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription>Schedule</CardDescription>
            <CardTitle className="text-base">
              {schedule?.enabled ? (
                <span className="text-success">enabled</span>
              ) : (
                <span className="text-muted-foreground">disabled</span>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">
              {schedule === null
                ? "GitHub API unavailable."
                : schedule.enabled && schedule.hourUtc !== null
                ? `Daily at ${String(schedule.hourUtc).padStart(2, "0")}:00 UTC`
                : "Set the hour in Settings to enable."}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription>Workflow</CardDescription>
            <CardTitle className="text-base">
              {inFlight ? (
                <span className="text-warning">running</span>
              ) : (
                "idle"
              )}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {inFlight ? (
              <a
                href={inFlight.html_url}
                target="_blank"
                rel="noreferrer"
                className="text-xs text-primary underline"
              >
                view on GitHub →
              </a>
            ) : (
              <p className="text-xs text-muted-foreground">No active run.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Trigger a sync now</CardTitle>
          <CardDescription>
            Bypasses the schedule. Defaults to dry-run for safety; uncheck for a
            real write.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form action={syncNow} className="flex flex-wrap items-center gap-3">
            <select
              name="store"
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
              defaultValue="all"
            >
              <option value="all">All stores</option>
              <option value="store1">store1 only</option>
              <option value="store2">store2 only</option>
            </select>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                name="dry_run"
                value="true"
                defaultChecked
                className="h-4 w-4"
              />
              Dry run
            </label>
            <Button type="submit">Trigger workflow</Button>
            <span className="text-xs text-muted-foreground">
              Runs in GitHub Actions; results show up here on the next page load.
            </span>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Stores</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {stores.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No stores yet. They'll appear after the first sync run when the
              cron seeds them from .env.
            </p>
          )}
          {stores.map((s) => (
            <div
              key={s.name}
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3"
            >
              <div>
                <div className="font-medium">{s.name}</div>
                <div className="text-xs text-muted-foreground">{s.domain}</div>
              </div>
              <div className="flex flex-wrap items-center gap-3 text-sm">
                <span>
                  markup{" "}
                  <span className="font-mono">
                    {(s.markup_pct * 100).toFixed(0)}%
                  </span>
                </span>
                <span>
                  in-stock qty{" "}
                  <span className="font-mono">{s.in_stock_qty}</span>
                </span>
                {s.enabled ? (
                  <Badge variant="success">enabled</Badge>
                ) : (
                  <Badge variant="outline">disabled</Badge>
                )}
                <span className="text-xs text-muted-foreground">
                  last sync {fmtRelative(s.last_sync_at)}
                </span>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Recent runs</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          {runs.length === 0 && (
            <p className="text-sm text-muted-foreground">No runs yet.</p>
          )}
          {runs.map((r) => (
            <Link
              key={r.id}
              href={`/runs/${r.id}`}
              className="flex items-center justify-between rounded-md px-3 py-2 hover:bg-muted"
            >
              <div className="flex items-center gap-3">
                <span className="font-mono text-xs text-muted-foreground">
                  #{r.id}
                </span>
                <span className="text-sm">
                  {fmtDateTime(r.started_at)}{" "}
                  <span className="text-muted-foreground">· {r.trigger}</span>
                  {r.dry_run ? (
                    <Badge variant="secondary" className="ml-2">
                      dry-run
                    </Badge>
                  ) : null}
                </span>
              </div>
              {statusBadge(r.status)}
            </Link>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
