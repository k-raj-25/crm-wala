import type { MetadataRoute } from "next";

/** Makes the CRM installable ("Add to Home screen" / "Install app"). The app opens on /app in its own window, with no
    browser bar. The manifest allows one colour, so the splash screen uses the dark look's background; once the page
    loads, ThemeColorSync (components/pwa) recolours the status bar to the person's own light or dark choice. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/app",
    name: "CRM Wala",
    short_name: "CRM Wala",
    description: "Leads, flats, follow-ups and your team, in one app on your phone.",
    start_url: "/app",
    scope: "/",
    display: "standalone",
    display_override: ["standalone", "minimal-ui"],
    orientation: "any",
    background_color: "#050914",
    theme_color: "#050914",
    lang: "en-IN",
    dir: "ltr",
    categories: ["business", "productivity"],
    prefer_related_applications: false,
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/maskable-192.png", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    // long-press the home-screen icon
    shortcuts: [
      { name: "Leads", url: "/app/leads", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "Today's Plan", url: "/app/tasks", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
      { name: "Projects", url: "/app/projects", icons: [{ src: "/icons/icon-192.png", sizes: "192x192" }] },
    ],
  };
}
