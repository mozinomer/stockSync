import Link from "next/link";
import { notFound } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Table, THead, TBody, TR, TH, TD } from "@/components/ui/table";
import { countItemsByAction, getRun, listRunItems, type SyncItem } from "@/lib/db";
import { fmtDateTime, fmtPrice } from "@/lib/utils";

export const dynamic = "force-dynamic";

function actionBadge(action: SyncItem["action"]) {
  switch (action) {
    case "created":
      return <Badge variant="success">created</Badge>;
    case "updated":
      return <Badge>updated</Badge>;
    case "skipped":
      return <Badge variant="outline">skipped</Badge>;
    case "removed_from_source":
      return <Badge variant="warning">removed</Badge>;
    case "error":
      return <Badge variant="destructive">error</Badge>;
  }
}

function priceDiff(oldP: number | null, newP: number | null): React.ReactNode {
  if (oldP === null && newP === null) return "—";
  if (oldP === null) return <span>{fmtPrice(newP)}</span>;
  if (newP === null) return <span>{fmtPrice(oldP)} → —</span>;
  if (Math.abs(oldP - newP) < 0.005)
    return <span className="text-muted-foreground">{fmtPrice(newP)}</span>;
  return (
    <span>
      <span className="text-muted-foreground line-through">{fmtPrice(oldP)}</span>{" "}
      <span className="font-medium">{fmtPrice(newP)}</span>
    </span>
  );
}

function availDiff(oldA: number | null, newA: number | null): React.ReactNode {
  if (oldA === null && newA === null) return "—";
  if (oldA === newA)
    return (
      <span className="text-muted-foreground">
        {newA ? "in stock" : "out"}
      </span>
    );
  return (
    <span>
      <span className="text-muted-foreground line-through">
        {oldA === null ? "—" : oldA ? "in" : "out"}
      </span>{" "}
      <span className="font-medium">{newA ? "in stock" : "out"}</span>
    </span>
  );
}

export default async function RunDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ action?: string; store?: string }>;
}) {
  const { id } = await params;
  const sp = await searchParams;
  const runId = Number(id);
  if (!Number.isInteger(runId)) notFound();

  const run = await getRun(runId);
  if (!run) notFound();

  const [items, counts] = await Promise.all([
    listRunItems(runId, { action: sp.action, store: sp.store }),
    countItemsByAction(runId),
  ]);

  const filterChip = (label: string, key: string, value: string | undefined) => {
    const url = new URL(`http://x/runs/${runId}`);
    if (value) url.searchParams.set(key, value);
    return (
      <Link
        href={`/runs/${runId}${url.search}`}
        className={
          (sp[key as keyof typeof sp] === value || (!value && !sp[key as keyof typeof sp]))
            ? "rounded-md bg-primary px-2 py-1 text-xs font-medium text-primary-foreground"
            : "rounded-md border px-2 py-1 text-xs hover:bg-muted"
        }
      >
        {label}
      </Link>
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link href="/runs" className="text-sm text-muted-foreground hover:underline">
          ← all runs
        </Link>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Run #{run.id}</h1>
          <p className="text-sm text-muted-foreground mt-1">
            {fmtDateTime(run.started_at)} — {run.trigger}
            {run.dry_run ? " · dry run" : " · live"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {run.status === "success" && <Badge variant="success">success</Badge>}
          {run.status === "partial" && <Badge variant="warning">partial</Badge>}
          {run.status === "failed" && <Badge variant="destructive">failed</Badge>}
          {run.status === "running" && <Badge variant="secondary">running</Badge>}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {(["created", "updated", "skipped", "removed_from_source", "error"] as const).map(
          (a) => (
            <Card key={a}>
              <CardHeader className="p-4">
                <CardDescription className="text-xs">{a}</CardDescription>
                <CardTitle className="text-2xl">{counts[a] ?? 0}</CardTitle>
              </CardHeader>
            </Card>
          )
        )}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Items ({items.length})</CardTitle>
          <CardDescription>Filter by action or store.</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-xs uppercase tracking-wide text-muted-foreground">
              action:
            </span>
            {filterChip("all", "action", undefined)}
            {filterChip("created", "action", "created")}
            {filterChip("updated", "action", "updated")}
            {filterChip("skipped", "action", "skipped")}
            {filterChip("removed", "action", "removed_from_source")}
            {filterChip("error", "action", "error")}
            <span className="ml-3 text-xs uppercase tracking-wide text-muted-foreground">
              store:
            </span>
            {filterChip("all", "store", undefined)}
            {filterChip("store1", "store", "store1")}
            {filterChip("store2", "store", "store2")}
          </div>

          {items.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No items match the current filter.
            </p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Store</TH>
                  <TH>SKU</TH>
                  <TH>Handle</TH>
                  <TH>Action</TH>
                  <TH>Price</TH>
                  <TH>Stock</TH>
                  <TH>Error</TH>
                </TR>
              </THead>
              <TBody>
                {items.map((it) => (
                  <TR key={it.id}>
                    <TD>{it.store_name}</TD>
                    <TD className="font-mono text-xs">{it.source_sku ?? "—"}</TD>
                    <TD className="text-xs text-muted-foreground">
                      {it.source_handle ?? "—"}
                    </TD>
                    <TD>{actionBadge(it.action)}</TD>
                    <TD>{priceDiff(it.old_price, it.new_price)}</TD>
                    <TD>{availDiff(it.old_available, it.new_available)}</TD>
                    <TD className="text-xs text-destructive">
                      {it.error_message ?? ""}
                    </TD>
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
