import { redirect } from "next/navigation";
import { checkPasswordAndIssueCookie, isAuthenticated } from "@/lib/auth";

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ from?: string; error?: string }>;
}) {
  if (await isAuthenticated()) redirect("/");

  const sp = await searchParams;
  const error = sp.error;

  async function login(formData: FormData) {
    "use server";
    const password = String(formData.get("password") ?? "");
    const ok = await checkPasswordAndIssueCookie(password);
    if (!ok) redirect("/login?error=1");
    const from = String(formData.get("from") ?? "/");
    redirect(from || "/");
  }

  return (
    <main className="min-h-screen flex items-center justify-center px-4">
      <form
        action={login}
        className="w-full max-w-sm space-y-6 rounded-xl border bg-card p-8 shadow-sm"
      >
        <div>
          <h1 className="text-2xl font-semibold">StockSync</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Sign in to view sync status.
          </p>
        </div>
        <input type="hidden" name="from" value={sp.from ?? "/"} />
        <div className="space-y-2">
          <label htmlFor="password" className="text-sm font-medium">
            Password
          </label>
          <input
            id="password"
            name="password"
            type="password"
            required
            autoFocus
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>
        {error && (
          <p className="text-sm text-destructive">Wrong password. Try again.</p>
        )}
        <button
          type="submit"
          className="w-full rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
        >
          Sign in
        </button>
      </form>
    </main>
  );
}
