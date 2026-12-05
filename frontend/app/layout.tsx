import "./globals.css";
import type { Metadata, Viewport } from "next";
import AppProvider from "@/components/AppProvider";

export const metadata: Metadata = {
  title: "Transfer",
  description: "Secure file transfer",
  icons: { icon: { url: "/transfer-logo.svg", type: "image/svg+xml" } },
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" suppressHydrationWarning>
      <body><AppProvider>{children}</AppProvider></body>
    </html>
  );
}
