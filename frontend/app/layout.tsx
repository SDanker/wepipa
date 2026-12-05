import "./globals.css";
import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import Shell from "@/components/Shell";
import AppProvider from "@/components/AppProvider";
import { dict, requestLanguage } from "@/lib/i18n";

export async function generateMetadata(): Promise<Metadata> {
  const lang = requestLanguage((await headers()).get("accept-language"));
  return {
    title: "Transfer",
    description: dict[lang].siteDescription,
    icons: { icon: { url: "/transfer-logo.svg", type: "image/svg+xml" } },
  };
}
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const lang = requestLanguage((await headers()).get("accept-language"));
  return (
    <html lang={lang} suppressHydrationWarning>
      <body><AppProvider initialLang={lang}><Shell>{children}</Shell></AppProvider></body>
    </html>
  );
}
