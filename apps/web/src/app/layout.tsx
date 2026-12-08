import type { Metadata, Viewport } from "next";
import { themeScript } from "@crm/ui";
import { Providers } from "@/components/providers";
import { langScript } from "@/lib/i18n/languages";
import { themeColorScript } from "@/lib/pwa-theme";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "CRM Wala — The simple CRM for real estate. See every flat at a glance.", template: "%s · CRM Wala" },
  description: "The CRM for realtors who are tired of complicated CRMs. See every tower, floor and flat — vacant, held, sold or rented — in one picture. 3-day free trial.",
  applicationName: "CRM Wala",
  // installed on an iPhone: opens full screen, named "CRM Wala" under its icon (Android reads app/manifest.ts)
  appleWebApp: { capable: true, title: "CRM Wala", statusBarStyle: "default" },
  icons: { icon: { url: "/brand/realtyxpo-mark.svg", type: "image/svg+xml" }, apple: "/icons/apple-touch-icon.png" },
  formatDetection: { telephone: false },
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeScript }} /><script dangerouslySetInnerHTML={{ __html: themeColorScript }} /><script dangerouslySetInnerHTML={{ __html: langScript }} /></head>
      <body suppressHydrationWarning><Providers>{children}</Providers></body>
    </html>
  );
}
