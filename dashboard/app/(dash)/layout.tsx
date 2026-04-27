import Link from "next/link";
import { redirect } from "next/navigation";
import { isAuthenticated, clearSessionCookie } from "@/lib/auth";

export default async function DashLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  if (!(await isAuthenticated())) redirect("/login");

  async function logout() {
    "use server";
    await clearSessionCookie();
    redirect("/login");
  }

  const links = [
    { href: "/", label: "Overview" },
    { href: "/runs", label: "History" },
    { href: "/removed", label: "Removed" },
    { href: "/errors", label: "Errors" },
    { href: "/settings", label: "Settings" },
  ];

  return (
    <div className="min-h-screen bg-background">
      <header className="border-b">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <Link href="/" className="text-base font-semibold">
            StockSync
          </Link>
          <nav className="flex items-center gap-1">
            {links.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                className="rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                {l.label}
              </Link>
            ))}
            <form action={logout}>
              <button
                type="submit"
                className="ml-2 rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                Logout
              </button>
            </form>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
    </div>
  );
}
