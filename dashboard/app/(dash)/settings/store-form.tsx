"use client";

import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import type { Store } from "@/lib/db";

export function StoreForm({
  store,
  onSave,
}: {
  store: Store;
  onSave: (
    name: string,
    patch: {
      markup_pct: number;
      in_stock_qty: number;
      enabled: number;
      update_images: number;
    }
  ) => Promise<void>;
}) {
  const [markupPct, setMarkupPct] = useState<string>(
    (store.markup_pct * 100).toFixed(2).replace(/\.00$/, "")
  );
  const [qty, setQty] = useState<string>(String(store.in_stock_qty));
  const [enabled, setEnabled] = useState<boolean>(!!store.enabled);
  const [updateImages, setUpdateImages] = useState<boolean>(!!store.update_images);
  const [pending, startTransition] = useTransition();
  const [msg, setMsg] = useState<string | null>(null);

  const submit = () => {
    setMsg(null);
    const m = Number(markupPct);
    const q = Number(qty);
    if (!Number.isFinite(m) || m < -100 || m > 1000) {
      setMsg("Markup must be a number between -100 and 1000.");
      return;
    }
    if (!Number.isInteger(q) || q < 0) {
      setMsg("Qty must be a non-negative integer.");
      return;
    }
    startTransition(async () => {
      try {
        await onSave(store.name, {
          markup_pct: m / 100,
          in_stock_qty: q,
          enabled: enabled ? 1 : 0,
          update_images: updateImages ? 1 : 0,
        });
        setMsg("Saved.");
      } catch (e) {
        setMsg(e instanceof Error ? e.message : "Save failed.");
      }
    });
  };

  return (
    <div className="space-y-4 rounded-md border p-4">
      <div className="flex items-center justify-between">
        <div>
          <div className="font-medium">{store.name}</div>
          <div className="text-xs text-muted-foreground">{store.domain}</div>
        </div>
        <div className="flex items-center gap-2">
          <Label htmlFor={`enabled-${store.name}`}>enabled</Label>
          <Switch
            id={`enabled-${store.name}`}
            checked={enabled}
            onCheckedChange={setEnabled}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={`markup-${store.name}`}>Markup % over source</Label>
          <Input
            id={`markup-${store.name}`}
            inputMode="decimal"
            value={markupPct}
            onChange={(e) => setMarkupPct(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            <code>0</code> = pass-through. <code>35</code> = +35%.
          </p>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor={`qty-${store.name}`}>In-stock quantity</Label>
          <Input
            id={`qty-${store.name}`}
            inputMode="numeric"
            value={qty}
            onChange={(e) => setQty(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            Set when the source says <code>available=true</code>.
          </p>
        </div>
      </div>

      <div className="flex items-start justify-between gap-3 rounded-md bg-muted/40 p-3">
        <div>
          <Label htmlFor={`images-${store.name}`}>Push product images</Label>
          <p className="text-xs text-muted-foreground mt-1">
            Bandwidth-heavy. Leave on for the first sync, then turn off — image URLs rarely change after creation.
          </p>
        </div>
        <Switch
          id={`images-${store.name}`}
          checked={updateImages}
          onCheckedChange={setUpdateImages}
        />
      </div>

      <div className="flex items-center gap-3">
        <Button onClick={submit} disabled={pending} size="sm">
          {pending ? "Saving…" : "Save"}
        </Button>
        {msg && (
          <span
            className={
              msg === "Saved." ? "text-sm text-success" : "text-sm text-destructive"
            }
          >
            {msg}
          </span>
        )}
      </div>
    </div>
  );
}
