import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export type LearnSection = "training" | "library" | "society";
export type LearnKind = "video" | "link" | "article" | "file";
export type LearnItem = {
  id: string; section: LearnSection; category: string | null; title: string; description: string | null; kind: LearnKind;
  url: string | null; body: string | null; project_id: string | null; project_name: string | null; audience: string[]; minutes: number | null; position: number;
  file: { id: string; name: string; mime: string; size: number } | null; done: boolean; done_count: number | null; starter?: boolean; created_by_name: string | null; created_at: string; updated_at: string;
};
export type LearnMeta = { categories: string[]; can_manage: boolean; members: number | null };
export type SectionStats = { total: number; done: number; minutes: number; minutes_left: number };
export type TeamRow = { user_id: string; name: string; role: string; training_done: number; training_total: number; library_done: number; library_total: number; last_at: string | null };
export type LearnOverview = {
  sections: Record<LearnSection, SectionStats>; can_manage: boolean; up_next: LearnItem[]; recent: LearnItem[];
  library_categories: { name: string; total: number; done: number }[]; society_notes: number; team?: TeamRow[];
};

export const learnKey = (section: LearnSection, projectId?: string) => ["learn", section, projectId ?? "all"];

export const useLearnItems = (section: LearnSection, projectId?: string) =>
  useQuery({
    queryKey: learnKey(section, projectId),
    queryFn: async () => {
      const r = await api.page<LearnItem>("/api/v1/learn/items", { section, project_id: projectId });
      return { items: r.data, meta: r.meta as unknown as LearnMeta };
    },
    staleTime: 30_000,
  });

export const useLearnOverview = () => useQuery({ queryKey: ["learn", "overview"], queryFn: () => api.get<LearnOverview>("/api/v1/learn/overview"), staleTime: 30_000 });

/** The player address for a YouTube, Vimeo, Loom or Google Drive link, so the video plays inside the CRM. It starts playing on open (Drive can't autoplay). */
export function embedUrl(url: string | null): string | null {
  if (!url) return null;
  const yt = /(?:youtu\.be\/|youtube\.com\/(?:watch\?(?:.*&)?v=|embed\/|shorts\/|live\/))([\w-]{11})/.exec(url);
  if (yt) return `https://www.youtube-nocookie.com/embed/${yt[1]}?rel=0&autoplay=1`;
  const vimeo = /vimeo\.com\/(?:video\/)?(\d+)/.exec(url);
  if (vimeo) return `https://player.vimeo.com/video/${vimeo[1]}?autoplay=1`;
  const loom = /loom\.com\/(?:share|embed)\/([\w-]+)/.exec(url);
  if (loom) return `https://www.loom.com/embed/${loom[1]}?autoplay=1`;
  const drive = /drive\.google\.com\/file\/d\/([\w-]+)/.exec(url);
  if (drive) return `https://drive.google.com/file/d/${drive[1]}/preview`;
  return null;
}

/** A still from a YouTube video, for the card. Other links get an icon instead. */
export function thumbUrl(url: string | null): string | null {
  const m = url ? /(?:youtu\.be\/|youtube\.com\/(?:watch\?(?:.*&)?v=|embed\/|shorts\/|live\/))([\w-]{11})/.exec(url) : null;
  return m ? `https://i.ytimg.com/vi/${m[1]}/hqdefault.jpg` : null;
}

const csrf = () => (typeof document === "undefined" ? "" : document.cookie.split("; ").find((c) => c.startsWith("crm_csrf="))?.split("=")[1] ?? "");

/** Uploads a (possibly large) video with a progress bar. fetch can't report upload progress, so this uses XHR. */
export function uploadLearnFile(id: string, file: File, onProgress: (pct: number) => void): Promise<LearnItem> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/v1/learn/items/${id}/file`);
    xhr.withCredentials = true;
    xhr.setRequestHeader("X-CSRF-Token", csrf());
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.onload = () => {
      let body: { data?: LearnItem; error?: { message?: string } } | null = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON, e.g. a proxy's "too large" page */ }
      if (xhr.status >= 200 && xhr.status < 300 && body?.data) resolve(body.data);
      else reject(new Error(xhr.status === 413 ? "That file is too big to upload. Try a shorter video, or add it as a YouTube link." : body?.error?.message ?? "The upload didn't finish. Please try again."));
    };
    xhr.onerror = () => reject(new Error("Can't reach the server. Check your connection and try again."));
    const fd = new FormData(); fd.append("file", file);
    xhr.send(fd);
  });
}

export const SECTION_INFO: Record<LearnSection, { title: string; blurb: string; href: string; add: string; empty: string; doneWord: string }> = {
  training: { title: "Employee Training", blurb: "JJ's training videos for assistants, employees and sales reps.", href: "/app/learn/training", add: "Add training video", empty: "No training videos yet", doneWord: "watched" },
  library: { title: "Real Estate Learning", blurb: "Sales training, property knowledge, real estate information and other useful resources.", href: "/app/learn/library", add: "Add resource", empty: "Nothing in the library yet", doneWord: "done" },
  society: { title: "Society Knowledge", blurb: "Every residential society and project you sell, with its details, plus the team's notes.", href: "/app/learn/societies", add: "Add society note", empty: "No society notes yet", doneWord: "read" },
};

export const KIND_LABEL: Record<LearnKind, string> = { video: "Video", link: "Link", article: "Article", file: "Document" };

/** How long, in words: 95 → "1 h 35 min". */
export const minutesText = (m: number) => (m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`);
