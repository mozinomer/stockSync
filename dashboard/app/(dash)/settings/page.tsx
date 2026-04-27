import { revalidatePath } from "next/cache";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { listStores, updateStore } from "@/lib/db";
import { getSchedule, setSchedule } from "@/lib/github";
import { ScheduleForm } from "./schedule-form";
import { StoreForm } from "./store-form";

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  const [stores, schedule] = await Promise.all([
    listStores(),
    getSchedule().catch(() => ({ enabled: false, hourUtc: null })),
  ]);

  async function saveStore(
    name: string,
    patch: { markup_pct: number; in_stock_qty: number; enabled: number }
  ) {
    "use server";
    await updateStore(name, patch);
    revalidatePath("/settings");
    revalidatePath("/");
  }

  async function saveSchedule(state: { enabled: boolean; hourUtc: number }) {
    "use server";
    await setSchedule({ enabled: state.enabled, hourUtc: state.hourUtc });
    revalidatePath("/settings");
    revalidatePath("/");
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold">Settings</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Per-store sync knobs and the daily cron schedule.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Schedule</CardTitle>
          <CardDescription>
            Backed by GitHub repo variables (<code>SYNC_ENABLED</code>,{" "}
            <code>SYNC_HOUR_UTC</code>). Changes take effect on the next hourly tick.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ScheduleForm initial={schedule} onSave={saveSchedule} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Stores</CardTitle>
          <CardDescription>
            Per-store markup and in-stock quantity. Disable a store to skip it
            without removing it.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {stores.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No stores yet. Run a sync first to seed them from .env.
            </p>
          )}
          {stores.map((s) => (
            <StoreForm key={s.name} store={s} onSave={saveStore} />
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
