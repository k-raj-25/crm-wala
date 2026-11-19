"use client";
import { useQuery } from "@tanstack/react-query";
import * as React from "react";
import { api } from "./api";
import { useAccess } from "./queries";

/** One field the assistant wants to change. `to` is what gets sent; people can edit it before approving. */
export type AiChange = { key: string; label: string; from: unknown; to: unknown; input: "text" | "number" | "money" | "select" | "datetime" | "date" | "textarea" | "tags" | "readonly"; options?: { value: string; label: string }[] | null; display_from?: unknown; display_to?: unknown };
/** `download`: the call answers with a file (a CSV, PDF or ZIP) that is saved on this device under that name. */
export type AiOp = { method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE"; path: string; body?: unknown; download?: string };
export type AiProposal = {
  id: string; kind: string; title: string; description?: string | null; record?: { type: string; id: string; name: string; url?: string } | null; changes: AiChange[]; ops: AiOp[]; undo?: AiOp[] | null;
  items?: { id: string; name: string; url?: string; hint?: string }[] | null; warning?: string | null; url?: string | null; open_result?: string; duplicates?: { id: string; name: string; type: string; url: string; match?: string }[];
  /** Set once someone approved, cancelled or undid the card, so a reopened chat doesn't ask again. */
  status?: "approved" | "cancelled" | "undone"; result_url?: string | null;
  /** From a voice chat: true when saying "yes" may approve this card. Bigger or irreversible changes need a tap. */
  voice_confirm?: boolean;
  /** From a voice chat: saved straight away without asking (new entries and small edits). `auto_results` lets it be undone. */
  auto?: boolean; auto_results?: Record<string, unknown>[];
  /** Check-in / check-out: the company wants the device's location ("ask": if allowed, "require": must have it), read just before saving. */
  needs_location?: "ask" | "require" | null;
  /** A call through the company number: in browser-calling mode this page then connects the call. */
  dial?: boolean;
  /** The button shown after approving, e.g. "Open WhatsApp chat" when open_result is a lead page on its chat tab. */
  open_label?: string;
};
/** What a voice answer puts on the screen besides its words. */
export type AiViewColumn = { key: string; label: string; format?: "money" | "percent" | "date" | "datetime" | "label" };
export type AiView =
  | { type: "table"; title: string; columns: AiViewColumn[]; rows: (Record<string, unknown> & { url?: string | null })[]; total: number }
  | { type: "detail"; title: string; entity?: string; url?: string | null; fields: { label: string; value: unknown; format?: AiViewColumn["format"] }[]; activity: { type?: string; title: string; when: string }[]; notes: string[] }
  | { type: "stats"; title: string; items: { label: string; value: unknown; format?: AiViewColumn["format"] }[] };
/** On any record the assistant created or changed (see services/ai_marks.py). */
export type AiMark = { created: boolean; updated: boolean; at?: string; by?: string | null };
export type AssistantMode = "voice" | "text";

/** Lets the voice assistant press Approve or Cancel on a card that is on the screen, after the person says yes or no. */
export type ProposalControl = { approve: () => Promise<true | string>; cancel: () => void; isOpen: () => boolean };
export const proposalControls = new Map<string, ProposalControl>();
export type AiChart = { type?: "bar" | "line" | "donut"; title?: string; data: Record<string, unknown>[]; x: string; series: { key: string; label: string }[]; format?: string | null };
export type AiStatus = { mode: "workspace" | "platform" | "basic"; provider: string; provider_label: string; model: string | null; features: Record<string, boolean>; audio_files: boolean; photos: boolean; can_manage: boolean; assistant_mode?: AssistantMode; natural_voice?: boolean; voices?: { id: string; label: string }[] };

export function useAiStatus() {
  const { has, can } = useAccess();
  return useQuery({ queryKey: ["ai-status"], enabled: has("ai_assistant") && can("ai.use"), staleTime: 60_000, queryFn: () => api.get<AiStatus>("/api/v1/ai/status") });
}

/** True when the plan, the role and the workspace's AI settings all allow `feature`. */
export function useAiFeature(feature: string) {
  const { has, can } = useAccess(); const s = useAiStatus();
  return has("ai_assistant") && can("ai.use") && !!s.data && s.data.features[feature] !== false;
}

const PH = /^\{\{([\w.]+)\}\}$/;
type Results = Record<string, unknown>[];
function fill(v: unknown, values: Record<string, unknown>, results: Results): unknown {
  if (typeof v === "string") {
    const m = v.match(PH);
    if (m) { const k = m[1]; if (k.startsWith("result.")) { const [, i, f] = k.split("."); return results[Number(i)]?.[f]; } return values[k]; }
    // inside a longer text: earlier results, and card values (a message the person may have edited); other {{...}} stay for the server
    return v.replace(/\{\{result\.(\d+)\.(\w+)\}\}/g, (_, i, f) => String(results[Number(i)]?.[f] ?? ""))
      .replace(/\{\{(\w+)\}\}/g, (all, k: string) => (k in values && values[k] != null ? String(values[k]) : all));
  }
  if (Array.isArray(v)) return v.map((x) => fill(x, values, results));
  if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, fill(x, values, results)]));
  return v;
}
export const fillText = (s: string, results: Results) => fill(s, {}, results) as string;

/** Only our own API, never a full URL or a path that climbs out of /api/v1. */
const safePath = (p: string) => p.startsWith("/api/v1/") && !p.includes("..") && !p.includes("//");
const withVia = (p: string) => p + (p.includes("?") ? "&" : "?") + "via=ai";

async function call(op: AiOp, body: unknown) {
  if (!safePath(op.path)) throw new Error("The assistant prepared a change this app can't make.");
  const path = withVia(op.path);
  if (op.download) return saveFile(op, path, body);
  switch (op.method) {
    case "GET": return api.get<Record<string, unknown>>(path);
    case "POST": return api.post<Record<string, unknown>>(path, body);
    case "PATCH": return api.patch<Record<string, unknown>>(path, body);
    case "PUT": return api.put<Record<string, unknown>>(path, body);
    case "DELETE": await api.delete(path); return {};
  }
}

/** Exports and PDFs: fetch the file as the signed-in person and save it, like the Download buttons on the pages do. */
async function saveFile(op: AiOp, path: string, body: unknown) {
  const res = await api.raw(op.method, path, op.method === "GET" ? undefined : body);
  if (!res.ok) {
    const e = (await res.json().catch(() => null))?.error;
    throw new Error(e?.message ?? "The download didn't work. Please try again.");
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = op.download!.replace(/[\\/:*?"<>|]+/g, "-"); document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return { downloaded: a.download };
}

/** This device's location for a check-in, or null when the person says no / it isn't available (the server decides if that's allowed). */
function deviceLocation(): Promise<{ lat: number; lng: number; accuracy: number } | null> {
  if (typeof navigator === "undefined" || !navigator.geolocation) return Promise.resolve(null);
  return new Promise((resolve) => navigator.geolocation.getCurrentPosition(
    (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude, accuracy: Math.round(pos.coords.accuracy) }),
    () => resolve(null), { enableHighAccuracy: true, timeout: 15_000, maximumAge: 60_000 }));
}

/** Runs the proposal's calls in order as the signed-in user. Later calls can use earlier results ({{result.0.id}}). */
export async function runProposal(p: AiProposal, edits: Record<string, unknown> = {}) {
  const values: Record<string, unknown> = { ...Object.fromEntries(p.changes.map((c) => [c.key, c.to])), ...edits };
  if (p.needs_location) {
    const loc = await deviceLocation();
    if (!loc && p.needs_location === "require") throw new Error("Your company needs your location to check in. Allow location for this site in the browser, then try again.");
    values.location = loc ?? undefined;
  }
  const results: Results = [];
  for (const op of p.ops) { const r = await call({ ...op, path: fill(op.path, values, results) as string }, fill(op.body, values, results)); results.push((r ?? {}) as Record<string, unknown>); }
  if (p.dial && results[0]?.via === "browser" && typeof results[0].id === "string") {
    const { dialInBrowser } = await import("@/components/calls/browser-phone");
    try { await dialInBrowser(results[0].id); }
    catch (e) { await api.post(`/api/v1/calling/calls/${results[0].id}/end`).catch(() => undefined); throw new Error(`Couldn't start the call here. ${(e as Error).message}`); }
  }
  return results;
}
export async function runUndo(p: AiProposal, results: Results) {
  for (const op of p.undo ?? []) await call({ ...op, path: fill(op.path, {}, results) as string }, fill(op.body, {}, results));
}
export const reportOutcome = (p: AiProposal, outcome: "approved" | "cancelled" | "undone" | "failed", error?: string, resultUrl?: string | null) => {
  if (outcome !== "failed") { p.status = outcome; if (resultUrl) p.result_url = resultUrl; } // keeps the card settled if it re-mounts
  return api.post("/api/v1/ai/proposals/outcome", { kind: p.kind, title: p.title.slice(0, 300), outcome, calls: p.ops.length, error: error?.slice(0, 300), proposal_id: p.id, result_url: resultUrl?.startsWith("/app/") ? resultUrl.slice(0, 300) : undefined }).catch(() => undefined);
};

export async function fileToImage(file: File): Promise<{ media_type: string; data: string }> {
  if (!/^image\/(png|jpeg|webp|gif)$/.test(file.type)) throw new Error("Use a PNG, JPG or WebP photo.");
  if (file.size > 5_000_000) throw new Error("Photos up to 5 MB, please.");
  const buf = new Uint8Array(await file.arrayBuffer()); let s = "";
  for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { media_type: file.type, data: btoa(s) };
}

type SR = { lang: string; continuous: boolean; interimResults: boolean; start: () => void; stop: () => void; onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null; onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null };

/** Browser dictation (Chrome, Edge, Safari). Final phrases are passed to onText as they're recognised. */
export function useDictation(onText: (t: string) => void) {
  const [on, setOn] = React.useState(false); const [error, setError] = React.useState<string | null>(null); const rec = React.useRef<SR | null>(null);
  const cb = React.useRef(onText); cb.current = onText;
  const supported = typeof window !== "undefined" && !!((window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition || (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition);
  const start = (lang = "en-IN") => {
    const W = window as unknown as { SpeechRecognition?: new () => SR; webkitSpeechRecognition?: new () => SR }; const C = W.SpeechRecognition ?? W.webkitSpeechRecognition;
    if (!C) { setError("Voice typing isn't available in this browser. Try Chrome, or upload a voice note."); return; }
    const r = new C(); r.lang = lang; r.continuous = true; r.interimResults = false;
    r.onresult = (e) => { for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) cb.current(e.results[i][0].transcript.trim()); };
    r.onend = () => setOn(false); r.onerror = (e) => { setError(e.error === "not-allowed" ? "Allow microphone access to dictate." : "Couldn't hear that. Try again."); setOn(false); };
    rec.current = r; setError(null); r.start(); setOn(true);
  };
  const stop = () => { rec.current?.stop(); setOn(false); };
  React.useEffect(() => () => rec.current?.stop(), []);
  return { on, start, stop, supported, error };
}

export const MODE_LABEL: Record<AiStatus["mode"], string> = { workspace: "Your AI key", platform: "CRM Wala AI", basic: "Basic mode" };
