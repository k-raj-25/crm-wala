import { api } from "@/lib/api";

/* A natural voice for the voice assistant. When the workspace's AI key is OpenAI's, the server turns each sentence into speech
   (POST /ai/speak, always in Marin, whatever the language) and this plays them one after another. The next sentence is fetched while the current one plays, so there is
   no gap between them and the first words start as soon as the first sentence is ready (not after the whole answer). */

export type PlayResult = { status: "done" } | { status: "cancelled" } | { status: "failed"; from: number };

// A tiny silent clip. Phones only let a page play audio after a tap, so playing this on the first tap unlocks the player.
const SILENCE = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";

export function createNaturalPlayer(fetchSentence: (text: string) => Promise<Blob> = speakBlob) {
  let el: HTMLAudioElement | null = null; let gen = 0; let release: (() => void) | null = null;
  const audio = () => (el ??= new Audio());
  return {
    /** Call from a tap so later playback is allowed. */
    unlock() { try { const a = audio(); a.src = SILENCE; void a.play().catch(() => undefined); } catch { /* no audio */ } },
    /** Reads the sentences in order; `onStart` runs the moment the first one is heard. Resolves when they are all read, it was cancelled, or a sentence could not be made (and which). */
    async play(parts: string[], onStart?: () => void): Promise<PlayResult> {
      const mine = ++gen; const jobs: (Promise<Blob> | undefined)[] = [];
      const job = (i: number) => { if (i < parts.length && !jobs[i]) { jobs[i] = fetchSentence(parts[i]); jobs[i]!.catch(() => undefined); } return jobs[i]; };
      for (let i = 0; i < parts.length; i++) {
        job(i); job(i + 1);
        let blob: Blob; try { blob = await job(i)!; } catch { return mine === gen ? { status: "failed", from: i } : { status: "cancelled" }; }
        if (mine !== gen) return { status: "cancelled" };
        const url = URL.createObjectURL(blob); const a = audio();
        const ok = await new Promise<boolean>((resolve) => {
          release = () => resolve(true);
          a.onended = () => resolve(true); a.onerror = () => resolve(false);
          a.src = url; a.play().then(() => { if (i === 0 && mine === gen) onStart?.(); }, () => resolve(false));
        });
        release = null; URL.revokeObjectURL(url);
        if (mine !== gen) return { status: "cancelled" };
        if (!ok) return { status: "failed", from: i };
      }
      return { status: "done" };
    },
    /** Stops at once (they started talking, or pressed Stop talking). */
    cancel() { gen++; try { el?.pause(); } catch { /* none */ } release?.(); release = null; },
  };
}

async function speakBlob(text: string): Promise<Blob> {
  const res = await api.raw("POST", "/api/v1/ai/speak", { text });
  if (!res.ok) throw new Error(String(res.status));
  return res.blob();
}
