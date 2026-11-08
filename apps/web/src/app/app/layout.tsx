export const dynamic = "force-dynamic";
import { AppShell } from "@/components/shell/app-shell";

/** `panel` is the slide-in lead panel (app/app/@panel). It stays empty except while a lead is opened from inside the app. */
export default function Layout({ children, panel }: { children: React.ReactNode; panel: React.ReactNode }) {
  return <AppShell panel={panel}>{children}</AppShell>;
}
