"use client";
/**
 * Browser calling (Twilio): the employee talks in the CRM page with their headset or the computer's microphone.
 * One Twilio Device per tab, kept in a tiny store so the Call button and the live-call card share it.
 * The page never learns the client's number: it only sends the CRM call id, and the server tells Twilio whom to ring.
 */
import * as React from "react";
import { api } from "@/lib/api";

type SdkDevice = import("@twilio/voice-sdk").Device;
type SdkCall = import("@twilio/voice-sdk").Call;

export type BrowserCall = { id: string | null; name: string | null; kind: "out" | "in"; state: "connecting" | "incoming" | "open"; muted: boolean };
export type PhoneState = { status: "off" | "starting" | "ready" | "error"; error: string | null; call: BrowserCall | null };

let state: PhoneState = { status: "off", error: null, call: null };
const subs = new Set<() => void>();
const set = (patch: Partial<PhoneState>) => { state = { ...state, ...patch }; subs.forEach((f) => f()); };
const setCall = (patch: Partial<BrowserCall>) => state.call && set({ call: { ...state.call, ...patch } });

let device: SdkDevice | null = null;
let current: SdkCall | null = null;
let starting: Promise<SdkDevice | null> | null = null;

const token = async () => (await api.get<{ token: string }>("/api/v1/calling/browser-token")).token;

function start(): Promise<SdkDevice | null> {
  if (device) return Promise.resolve(device);
  if (starting) return starting;
  set({ status: "starting" });
  starting = (async () => {
    try {
      const { Device } = await import("@twilio/voice-sdk");
      const d = new Device(await token(), { closeProtection: "A call is in progress. Leaving this page ends it." });
      d.on("tokenWillExpire", async () => { try { d.updateToken(await token()); } catch { /* the next call fetches a fresh one */ } });
      d.on("incoming", (c: SdkCall) => { if (current) c.reject(); else track(c, "in"); });
      d.on("error", (e: { message?: string }) => set({ error: e?.message ?? "Browser calling stopped working." }));
      await d.register();
      device = d;
      set({ status: "ready", error: null });
      return d;
    } catch (e) {
      set({ status: "error", error: (e as Error).message });
      return null;
    } finally { starting = null; }
  })();
  return starting;
}

function stop() {
  current?.disconnect(); device?.destroy();
  device = null; current = null;
  set({ status: "off", error: null, call: null });
}

function track(c: SdkCall, kind: "out" | "in", id?: string) {
  current = c;
  const p = c.customParameters;
  set({ call: { id: id ?? p.get("call_id") ?? null, name: p.get("name") ?? null, kind, state: kind === "in" ? "incoming" : "connecting", muted: false } });
  const end = () => { if (current === c) { current = null; set({ call: null }); } };
  c.on("accept", () => setCall({ state: "open" }));
  c.on("mute", (m: boolean) => setCall({ muted: m }));
  c.on("disconnect", end); c.on("cancel", end); c.on("reject", end); c.on("error", end);
}

/** Start an outgoing browser call for a call the server has just created. */
export async function dialInBrowser(callId: string) {
  if (current) throw new Error("You're already on a call in this tab.");
  const d = await start();
  if (!d) throw new Error(state.error ?? "Browser calling couldn't start.");
  const c = await d.connect({ params: { call_id: callId } });
  track(c, "out", callId);
}

export const phone = {
  answer: () => current?.accept(),
  decline: () => current?.reject(),
  hangUp: () => current?.disconnect(),
  mute: (on: boolean) => current?.mute(on),
};

export function useBrowserPhone() {
  return React.useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => state, () => state);
}

/** Registers this tab for incoming calls while browser calling is on, and lets go when it's turned off. */
export function BrowserPhoneBoot({ on }: { on: boolean }) {
  React.useEffect(() => { if (!on) return; start(); return () => stop(); }, [on]);
  return null;
}
