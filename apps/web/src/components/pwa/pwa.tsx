"use client";
import { CheckCircle2, Copy, Download, MonitorSmartphone, MoreVertical, PlusSquare, RefreshCw, Share, ShieldCheck, Smartphone, WifiOff } from "lucide-react";
import QRCode from "qrcode";
import * as React from "react";
import { Badge, Button, cn, useToast } from "@crm/ui";
import { SettingsSection } from "@/components/settings/ui";
import { applyUpdate, checkForUpdate, platform, promptInstall, registerServiceWorker, usePwa, type Platform } from "@/lib/pwa";
import { BAR } from "@/lib/pwa-theme";

/** Mounted once for the whole site: starts the service worker, offers "Refresh" when a new version has downloaded, and
    keeps the phone's status bar the same colour as the page (light or dark, whatever the person picked). */
export function PwaRoot() {
  const { updateReady } = usePwa(); const toast = useToast();
  React.useEffect(() => { registerServiceWorker(); }, []);
  React.useEffect(() => {
    if (!updateReady) return;
    toast.toast({ tone: "info", title: "A new version of CRM Wala is ready", description: "Refresh to start using it. Anything you've saved stays as it is.", action: { label: "Refresh now", onClick: applyUpdate }, duration: 24 * 3600_000 });
  }, [updateReady]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => {
    const root = document.documentElement;
    const paint = () => { const m = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]'); if (m) m.content = root.classList.contains("dark") ? BAR.dark : BAR.light; };
    paint();
    const mo = new MutationObserver(paint); mo.observe(root, { attributes: true, attributeFilter: ["class"] });
    return () => mo.disconnect();
  }, []);
  return null;
}

/** A thin bar in the app while the phone has no internet, so a failed save never looks like the CRM's fault. */
export function OfflineBanner() {
  const [offline, setOffline] = React.useState(false);
  React.useEffect(() => {
    const on = () => setOffline(!navigator.onLine); on();
    window.addEventListener("online", on); window.addEventListener("offline", on);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", on); };
  }, []);
  if (!offline) return null;
  return (
    <div role="status" className="glass mx-3 mt-3 flex items-center justify-center gap-2 rounded-2xl border border-border bg-warning-soft px-4 py-1.5 text-center text-[0.8125rem] text-warning sm:mx-8 sm:rounded-full">
      <WifiOff className="size-4 shrink-0" /><span>You're offline. Nothing new can load or save until the internet is back.</span>
    </div>
  );
}

// Plain sentences (no bold inside) so each one is translated whole; menu names stay as the browser shows them.
const STEPS: Record<Platform, { icon: React.ReactNode; text: string }[]> = {
  ios: [
    { icon: <Share />, text: "Open this page in Safari and tap the Share button (the square with an arrow)." },
    { icon: <PlusSquare />, text: "Scroll down and tap Add to Home Screen." },
    { icon: <CheckCircle2 />, text: "Tap Add. CRM Wala now sits on your home screen like any other app." },
  ],
  android: [
    { icon: <MoreVertical />, text: "Tap the browser menu (⋮ at the top right in Chrome)." },
    { icon: <Download />, text: "Tap Install app or Add to Home screen." },
    { icon: <CheckCircle2 />, text: "Tap Install. CRM Wala now sits on your home screen like any other app." },
  ],
  desktop: [
    { icon: <Download />, text: "In Chrome or Edge, click the install icon at the right end of the address bar, or open the browser menu and pick Install CRM Wala." },
    { icon: <CheckCircle2 />, text: "Click Install. CRM Wala opens in its own window and gets a place on your taskbar or dock." },
  ],
};

/** Settings → Install the app: one button where the browser allows it, simple steps everywhere else. */
export function InstallAppSettings() {
  const pwa = usePwa(); const toast = useToast();
  const [plat, setPlat] = React.useState<Platform>("desktop"); React.useEffect(() => setPlat(platform()), []);
  const [checking, setChecking] = React.useState(false);
  const installedHere = pwa.standalone;
  const check = async () => {
    setChecking(true);
    const r = await checkForUpdate();
    setChecking(false);
    if (r === "latest") toast.success("You have the latest version");
    else if (r === "dev") toast.toast({ tone: "info", title: "This is the development copy", description: "It picks up code changes by itself, so there are no updates to check for here." });
    else if (r === "offline") toast.toast({ tone: "info", title: "Couldn't check right now", description: "Make sure you're online and try again." });
  };
  return (
    <div className="space-y-6">
      <SettingsSection title="Install the app" description="Put CRM Wala on your phone's home screen. It opens full screen in its own window, without the browser's address bar, and signs you in like the website does.">
        {installedHere ? (
          <div className="flex items-start gap-3 rounded-xl border border-border bg-success-soft p-4 text-sm"><CheckCircle2 className="mt-0.5 size-5 shrink-0 text-success" /><div><p className="font-medium">You're using the installed app.</p><p className="mt-0.5 text-fg-muted">To install it on another phone, open the CRM there and come to this page.</p></div></div>
        ) : pwa.installed ? (
          <div className="flex items-start gap-3 rounded-xl border border-border bg-success-soft p-4 text-sm"><CheckCircle2 className="mt-0.5 size-5 shrink-0 text-success" /><p className="font-medium">Installed. Open CRM Wala from your home screen or app list.</p></div>
        ) : (
          <div className="space-y-5">
            {pwa.canInstall && (
              <div className="flex flex-col items-start gap-3 rounded-xl border border-border bg-primary-soft p-4 sm:flex-row sm:items-center sm:justify-between">
                <p className="flex items-center gap-2 text-sm font-medium"><Smartphone className="size-5 shrink-0 text-primary" />This browser can install CRM Wala in one tap.</p>
                <Button onClick={async () => { if (await promptInstall()) toast.success("CRM Wala is installed", "Open it from your home screen."); }}><Download /> Install CRM Wala</Button>
              </div>
            )}
            <div>
              <p className="text-sm font-medium">{pwa.canInstall ? "Or do it yourself:" : plat === "ios" ? "On iPhone and iPad:" : plat === "android" ? "On Android:" : "On a computer:"}</p>
              <ol className="mt-3 space-y-2.5">
                {STEPS[plat].map((s, i) => (
                  <li key={i} className="flex items-start gap-3 text-sm"><span className="grid size-7 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary">{i + 1}</span><span className="mt-1 flex-1 text-fg-muted">{s.text}</span><span className="mt-0.5 hidden text-fg-subtle sm:block [&_svg]:size-5" aria-hidden>{s.icon}</span></li>
                ))}
              </ol>
              <OtherDevices current={plat} />
            </div>
          </div>
        )}
      </SettingsSection>
      {plat === "desktop" && <PhoneQr />}
      <SettingsSection title="How the app keeps your data safe">
        <ul className="space-y-3 text-sm text-fg-muted">
          <li className="flex gap-3"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" /><span>Leads, clients, phone numbers and photos are never stored on the phone. They load fresh from the server each time, so everyone always sees the latest.</span></li>
          <li className="flex gap-3"><WifiOff className="mt-0.5 size-4 shrink-0 text-fg-subtle" /><span>With no internet the app shows a "You're offline" page instead of a browser error. It needs the internet to work.</span></li>
          <li className="flex gap-3"><Smartphone className="mt-0.5 size-4 shrink-0 text-fg-subtle" /><span>Signing out clears what this phone was holding for you, so the next person who signs in on it sees nothing of yours.</span></li>
        </ul>
      </SettingsSection>
      <SettingsSection title="Version" description="The app updates itself. When a new version is ready you'll see a Refresh button at the bottom of the screen.">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm"><span className="text-fg-muted">This version: </span><code className="rounded-[2px] bg-bg-subtle px-1.5 py-0.5 text-xs" translate="no">{pwa.version ?? "development"}</code>{pwa.updateReady && <Badge tone="primary" className="ml-2">Update ready</Badge>}</p>
          {pwa.updateReady ? <Button onClick={applyUpdate}><RefreshCw /> Refresh now</Button> : <Button variant="secondary" loading={checking} onClick={check}><RefreshCw /> Check for updates</Button>}
        </div>
      </SettingsSection>
    </div>
  );
}

/** "Installing on another phone?" with the steps for the other kinds of device, folded away. */
function OtherDevices({ current }: { current: Platform }) {
  const [open, setOpen] = React.useState<Platform | null>(null);
  const others = (["ios", "android", "desktop"] as const).filter((p) => p !== current);
  const name = { ios: "iPhone or iPad", android: "Android phone", desktop: "Computer" };
  return (
    <div className="mt-5 border-t border-border pt-4">
      <p className="text-xs text-fg-subtle">Steps for another device:</p>
      <div className="mt-2 flex flex-wrap gap-2">{others.map((p) => <Button key={p} size="sm" variant={open === p ? "primary" : "secondary"} onClick={() => setOpen(open === p ? null : p)}><MonitorSmartphone /> {name[p]}</Button>)}</div>
      {open && <ol className="mt-3 space-y-2">{STEPS[open].map((s, i) => <li key={i} className={cn("flex items-start gap-3 text-sm")}><span className="grid size-6 shrink-0 place-items-center rounded-full bg-bg-subtle text-xs font-semibold">{i + 1}</span><span className="mt-0.5 flex-1 text-fg-muted">{s.text}</span></li>)}</ol>}
    </div>
  );
}

/** Desktop only: a QR code that opens the CRM on a phone, made in the browser so nothing leaves the app. */
function PhoneQr() {
  const toast = useToast();
  const [link, setLink] = React.useState(""); const [png, setPng] = React.useState("");
  React.useEffect(() => {
    const url = `${window.location.origin}/app`; setLink(url);
    QRCode.toDataURL(url, { margin: 2, width: 640, errorCorrectionLevel: "M" }).then(setPng).catch(() => setPng(""));
  }, []);
  const copy = async () => { try { await navigator.clipboard.writeText(link); toast.success("Link copied"); } catch { toast.toast({ tone: "info", title: "Couldn't copy", description: link }); } };
  return (
    <SettingsSection title="Install on your phone" description="Scan this with your phone's camera to open the CRM there, then add it to the home screen.">
      <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-start">
        <div className="shrink-0 rounded-xl border border-border bg-white p-2">
          {png ? <img src={png} alt="QR code that opens CRM Wala on a phone" width={176} height={176} className="size-44" /> : <div className="size-44" />}
        </div>
        <div className="min-w-0 flex-1 space-y-4">
          <ol className="space-y-2 text-sm text-fg-muted">
            <li><span className="font-medium text-fg">1.</span> Point your phone's camera at the code and tap the link.</li>
            <li><span className="font-medium text-fg">2.</span> Android Chrome: tap the menu (⋮), then Install app. iPhone Safari: tap Share, then Add to Home Screen.</li>
          </ol>
          <p className="break-all text-xs text-fg-subtle" translate="no">{link}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={copy} disabled={!link}><Copy /> Copy link</Button>
            <Button variant="secondary" size="sm" disabled={!png} onClick={() => { const a = document.createElement("a"); a.href = png; a.download = "crm-wala-install-qr.png"; a.click(); }}><Download /> Download QR (PNG)</Button>
          </div>
        </div>
      </div>
    </SettingsSection>
  );
}
