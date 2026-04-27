import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "StockSync",
  description: "Sync Go 4 Sports catalog to your Shopify stores.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
