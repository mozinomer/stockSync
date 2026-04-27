import Link from "next/link";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Table, THead, TBody, TR, TH, TD } from "@/components/ui/table";
import { listRecentErrors } from "@/lib/db";
import { fmtDateTime } from "@/lib/utils";

export const dynamic = "force-dynamic";

export default async function ErrorsPage() {
  const errors = await listRecentErrors(100);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Errors</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Last 100 failed sync items across all runs.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{errors.length} failure{errors.length === 1 ? "" : "s"}</CardTitle>
          <CardDescription>Most recent first.</CardDescription>
        </CardHeader>
        <CardContent>
          {errors.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No errors. ✓
            </p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Run</TH>
                  <TH>When</TH>
                  <TH>Store</TH>
                  <TH>SKU</TH>
                  <TH>Error</TH>
                </TR>
              </THead>
              <TBody>
                {errors.map((e) => (
                  <TR key={e.id}>
                    <TD>
                      <Link
                        href={`/runs/${e.run_id}?action=error`}
                        className="text-primary hover:underline"
                      >
                        #{e.run_id}
                      </Link>
                    </TD>
                    <TD className="text-xs">{fmtDateTime(e.run_started_at)}</TD>
                    <TD>{e.store_name}</TD>
                    <TD className="font-mono text-xs">{e.source_sku ?? "—"}</TD>
                    <TD className="text-xs text-destructive">
                      {e.error_message ?? ""}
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
