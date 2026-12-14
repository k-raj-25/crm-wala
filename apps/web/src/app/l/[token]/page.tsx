import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ShortlistPage } from "@/components/shortlists/shortlist-page";
import type { ShortlistPageData } from "@/components/shortlists/shortlist-page";

// Same API the /api rewrite in next.config points at: a full URL, or a bare host:port from Render's private network.
const RAW_API = process.env.API_URL ?? "http://localhost:5000";
const API = /^https?:\/\//.test(RAW_API) ? RAW_API : `http://${RAW_API}`;

type Props = { params: Promise<{ token: string }> };

async function load(token: string): Promise<ShortlistPageData | null> {
  if (!/^[\w-]{20,64}$/.test(token)) return null;
  const res = await fetch(`${API}/api/v1/public/shortlists/${token}`, { cache: "no-store" }).catch(() => null);
  if (!res) throw new Error("The shortlist is unavailable right now");
  if (res.status === 404) return null;
  if (!res.ok) throw new Error("The shortlist is unavailable right now");
  return (await res.json()).data as ShortlistPageData;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const d = await load((await params).token).catch(() => null);
  if (!d) return { title: "Your shortlist", robots: { index: false, follow: false } };
  const n = d.items.length;
  const title = d.shared_with ? `${n} ${n === 1 ? "home" : "homes"} picked for ${d.shared_with}` : `${n} ${n === 1 ? "home" : "homes"} picked for you`;
  const description = d.advisor ? `From ${d.advisor.name}${d.company ? `, ${d.company.name}` : ""}. Tap Like or Not for me on each.` : "Tap Like or Not for me on each.";
  const image = d.items.find((i) => i.photos.length)?.photos[0]?.url;
  // the WhatsApp preview card
  return {
    title: { absolute: d.company?.name ? `${title} · ${d.company.name}` : title },
    description,
    robots: { index: false, follow: false },
    openGraph: { title, description, type: "website", images: image ? [{ url: image }] : undefined },
  };
}

export default async function Page({ params }: Props) {
  const { token } = await params;
  const data = await load(token);
  if (!data) notFound();
  return <ShortlistPage data={data} token={token} />;
}
