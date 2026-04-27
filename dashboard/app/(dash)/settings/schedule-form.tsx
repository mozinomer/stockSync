"use client";

import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";

export function ScheduleForm({
  initial,
  onSave,
}: {
  initial: { enabled: boolean; hourUtc: number | null };
  onSave: (state: { enabled: boolean; hourUtc: number }) => Promise<void>;
}) {
  const [enabled, setEnabled] = useState(initial.enabled);
  const [hour, setHour] = useState<string>(
    initial.hourUtc !== null ? String(initial.hourUtc) : "16"
  );
  const [pending, startTransition] = useTransition();
  const [msg, setMsg] = useState<string | null>(null);

  const submit = () => {
    setMsg(null);
    const h = Number(hour);
    if (!Number.isInteger(h) || h < 0 || h > 23) {
      setMsg("Hour must be an integer 0–23.");
      return;
    }
    startTransition(async () => {
      try {
        await onSave({ enabled, hourUtc: h });
        setMsg("Saved.");
      } catch (e) {
        setMsg(e instanceof Error ? e.message : "Save failed.");
      }
    });
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between rounded-md border p-3">
        <div>
          <Label htmlFor="enabled">Daily cron</Label>
          <p className="text-xs text-muted-foreground">
            When on, the sync runs every day at the configured UTC hour.
          </p>
        </div>
        <Switch
          id="enabled"
          checked={enabled}
          onCheckedChange={setEnabled}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="hour">Hour (UTC, 0–23)</Label>
        <Input
          id="hour"
          inputMode="numeric"
          pattern="[0-9]*"
          value={hour}
          onChange={(e) => setHour(e.target.value)}
          className="max-w-[120px]"
        />
        <p className="text-xs text-muted-foreground">
          e.g. <code>16</code> = 16:00 UTC = 02:00 AEST next day.
        </p>
      </div>

      <div className="flex items-center gap-3">
        <Button onClick={submit} disabled={pending}>
          {pending ? "Saving…" : "Save schedule"}
        </Button>
        {msg && (
          <span
            className={
              msg === "Saved."
                ? "text-sm text-success"
                : "text-sm text-destructive"
            }
          >
            {msg}
          </span>
        )}
      </div>
    </div>
  );
}
