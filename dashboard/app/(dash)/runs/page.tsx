import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Table, THead, TBody, TR, TH, TD } from "@/components/ui/table";
import { listRecentRuns } from "@/lib/db";
import { fmtDateTime } from "@/lib/utils";

export const dynamic = "force-dynamic";

function statusBadge(status: string) {
  if (status === "success") return <Badge variant="success">success</Badge>;
  if (status === "partial") return <Badge variant="warning">partial</Badge>;
  if (status === "failed") return <Badge variant="destructive">failed</Badge>;
  if (status === "running") return <Badge variant="secondary">running</Badge>;
  return <Badge variant="outline">{status}</Badge>;
}

function durationMs(start: string, end: string | null): string {
  if (!end) return "—";
  const ms = new Date(end).getTime() - new Date(start).getTime();
  if (!Number.isFinite(ms)) return "—";
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  const m = Math.floor(ms / 60_000);
  const s = Math.floor((ms % 60_000) / 1000);
  return `${m}m ${s}s`;
}

export default async function RunsPage() {
  const runs = await listRecentRuns(30);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Sync history</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Last 30 runs. Click into a run for the per-product detail.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Runs</CardTitle>
          <CardDescription>Most recent first.</CardDescription>
        </CardHeader>
        <CardContent>
          {runs.length === 0 ? (
            <p className="text-sm text-muted-foreground">No runs yet.</p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>#</TH>
                  <TH>Started</TH>
                  <TH>Duration</TH>
                  <TH>Trigger</TH>
                  <TH>Mode</TH>
                  <TH>Status</TH>
                </TR>
              </THead>
              <TBody>
                {runs.map((r) => (
                  <TR
                    key={r.id}
                    className="cursor-pointer"
                  >
                    <TD className="font-mono text-xs text-muted-foreground">
                      <Link href={`/runs/${r.id}`}>#{r.id}</Link>
                    </TD>
                    <TD>
                      <Link href={`/runs/${r.id}`}>
                        {fmtDateTime(r.started_at)}
                      </Link>
                    </TD>
                    <TD>{durationMs(r.started_at, r.finished_at)}</TD>
                    <TD>{r.trigger}</TD>
                    <TD>
                      {r.dry_run ? (
                        <Badge variant="secondary">dry-run</Badge>
                      ) : (
                        <Badge variant="outline">live</Badge>
                      )}
                    </TD>
                    <TD>{statusBadge(r.status)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
