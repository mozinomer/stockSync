import Link from "next/link";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Table, THead, TBody, TR, TH, TD } from "@/components/ui/table";
import { listRecentRemoved } from "@/lib/db";
import { fmtDateTime, fmtPrice } from "@/lib/utils";

export const dynamic = "force-dynamic";

export default async function RemovedPage() {
  const rows = await listRecentRemoved(200);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Removed from source</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Products previously synced that have since disappeared from the Go 4
          Sports feed. Their destination quantity is set to{" "}
          <code>0</code> automatically — they are <strong>never</strong> deleted.
          Decide what to do with each one (keep listed, archive, delete) in the
          destination Shopify admin.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>
            {rows.length} flagged item{rows.length === 1 ? "" : "s"}
          </CardTitle>
          <CardDescription>
            Most recent disappearance per (store, SKU). Click the run number to
            jump back to that run.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {rows.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              Nothing has gone missing from source yet. ✓
            </p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>When detected</TH>
                  <TH>Store</TH>
                  <TH>SKU</TH>
                  <TH>Handle</TH>
                  <TH>Last known price</TH>
                  <TH>Run</TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((r) => (
                  <TR key={r.id}>
                    <TD className="text-xs">{fmtDateTime(r.run_started_at)}</TD>
                    <TD>{r.store_name}</TD>
                    <TD className="font-mono text-xs">{r.source_sku ?? "—"}</TD>
                    <TD className="text-xs text-muted-foreground">
                      {r.source_handle ?? "—"}
                    </TD>
                    <TD>{fmtPrice(r.old_price)}</TD>
                    <TD>
                      <Link
                        href={`/runs/${r.run_id}?action=removed_from_source`}
                        className="text-primary hover:underline"
                      >
                        #{r.run_id}
                      </Link>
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
