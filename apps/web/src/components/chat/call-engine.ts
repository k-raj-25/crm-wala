"use client";
/**
 * Calls between colleagues, browser to browser (WebRTC). One call at a time per tab, kept in a tiny store so the chat,
 * the incoming-call card and the call window all share it.
 *
 * - Every person in the call connects directly to every other person ("mesh"), up to 8 people.
 * - The server only passes the connection messages along (offer, answer, network candidates): each browser asks for its
 *   messages about once a second, which also tells the server it is still in the call.
 * - "Perfect negotiation": either side may (re)start the connection at any time, e.g. when someone turns on their camera
 *   or shares their screen; when both start at once, the one with the larger id gives way ("polite").
 * - Recording mixes everyone's sound in this browser and uploads it to the chat when it stops (audio only).
 */
import { api } from "@/lib/api";
import type { CallParticipant, CallView, ChatConfig } from "@/lib/team-chat";

type Peer = { pc: RTCPeerConnection; polite: boolean; makingOffer: boolean; ignoreOffer: boolean; stream: MediaStream; pending: RTCIceCandidateInit[] };
export type LiveCall = {
  call: CallView; title: string; phase: "outgoing" | "connecting" | "live" | "ended"; note: string | null;
  muted: boolean; camera: boolean; screen: boolean; recording: boolean; recordingSince: number | null; minimized: boolean;
  local: MediaStream | null; remote: Record<string, MediaStream>; since: number; uploading: boolean;
};

let state: LiveCall | null = null;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
const set = (v: LiveCall | null) => { state = v; emit(); };
const patch = (p: Partial<LiveCall>) => { if (state) set({ ...state, ...p }); };
export const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
export const snapshot = () => state;

let me = "";
let config: ChatConfig | null = null;
let peers = new Map<string, Peer>();
let timer: ReturnType<typeof setTimeout> | null = null;
let seq = 0;
/** Messages already handled. Each ask looks a little further back than the newest one seen, because two messages saved at
 *  the same moment can become visible out of order; this set makes sure none is handled twice. */
let seen = new Set<number>();
let stopped = true;
let camTrack: MediaStreamTrack | null = null;
let screenTrack: MediaStreamTrack | null = null;
let recorder: MediaRecorder | null = null;
let recParts: Blob[] = [];
let mix: { ctx: AudioContext; dest: MediaStreamAudioDestinationNode; added: Set<string> } | null = null;
let onEnded: ((call: CallView) => void) | null = null;

export function setCallUser(id: string) { me = id; }
export function onCallEnded(f: (call: CallView) => void) { onEnded = f; }

async function getConfig(): Promise<ChatConfig> {
  config ??= await api.get<ChatConfig>("/api/v1/chat/config");
  return config;
}

function micError(e: unknown): Error {
  const n = (e as Error)?.name;
  if (n === "NotAllowedError") return new Error("Allow the microphone (and camera for video) for this site, then try again.");
  if (n === "NotFoundError") return new Error("No microphone was found on this device.");
  return e instanceof Error ? e : new Error("Couldn't start the call.");
}

async function getMedia(video: boolean): Promise<MediaStream> {
  if (typeof RTCPeerConnection === "undefined" || !navigator.mediaDevices?.getUserMedia) throw new Error("This browser can't make calls. Try Chrome, Edge, Safari or Firefox.");
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: video ? { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" } : false });
  } catch (e) {
    if (video) { // no camera, or it's in use: join with sound only
      try { return await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e2) { throw micError(e2); }
    }
    throw micError(e);
  }
}

const send = (to: string, kind: string, payload: unknown) =>
  state && api.post(`/api/v1/chat/calls/${state.call.id}/signal`, { to, kind, payload: JSON.parse(JSON.stringify(payload)) }).catch(() => undefined);

function peerFor(uid: string): Peer {
  let p = peers.get(uid);
  if (p) return p;
  const pc = new RTCPeerConnection({ iceServers: config?.ice_servers ?? [{ urls: "stun:stun.l.google.com:19302" }] });
  p = { pc, polite: me > uid, makingOffer: false, ignoreOffer: false, stream: new MediaStream(), pending: [] };
  peers.set(uid, p);
  const local = state?.local;
  local?.getTracks().forEach((t) => pc.addTrack(t, local));
  const vid = screenTrack ?? camTrack;
  if (vid && local && !local.getVideoTracks().includes(vid)) pc.addTrack(vid, local);
  const peer = p;
  pc.ontrack = (e) => {
    if (!peer.stream.getTracks().includes(e.track)) peer.stream.addTrack(e.track);
    e.track.onunmute = () => refreshRemote(uid);
    e.track.onended = () => { peer.stream.removeTrack(e.track); refreshRemote(uid); };
    refreshRemote(uid);
    if (e.track.kind === "audio") addToMix(uid, peer.stream);
  };
  pc.onicecandidate = ({ candidate }) => { if (candidate) void send(uid, "ice", { candidate: candidate.toJSON() }); };
  pc.onnegotiationneeded = async () => {
    try {
      peer.makingOffer = true;
      await pc.setLocalDescription();
      void send(uid, "offer", { description: pc.localDescription });
    } catch { /* the next change tries again */ } finally { peer.makingOffer = false; }
  };
  pc.onconnectionstatechange = () => {
    if (pc.connectionState === "connected" && state && state.phase !== "live" && state.phase !== "ended") patch({ phase: "live", note: null, since: state.call.answered_at ? Date.parse(state.call.answered_at) : Date.now() });
    if (pc.connectionState === "failed") pc.restartIce();
  };
  return p;
}

function refreshRemote(uid: string) {
  const p = peers.get(uid); if (!state || !p) return;
  // a new MediaStream object makes the video element pick up added or removed tracks
  patch({ remote: { ...state.remote, [uid]: new MediaStream(p.stream.getTracks()) } });
}

function dropPeer(uid: string) {
  const p = peers.get(uid); if (!p) return;
  p.pc.close(); peers.delete(uid);
  if (state) { const r = { ...state.remote }; delete r[uid]; patch({ remote: r }); }
}

async function onSignal(s: { from: string; kind: string; payload: { description?: RTCSessionDescriptionInit; candidate?: RTCIceCandidateInit } }) {
  const p = peerFor(s.from);
  const { pc } = p;
  try {
    if (s.payload.description) {
      const d = s.payload.description;
      const collision = d.type === "offer" && (p.makingOffer || pc.signalingState !== "stable");
      p.ignoreOffer = !p.polite && collision;
      if (p.ignoreOffer) return;
      await pc.setRemoteDescription(d);
      for (const c of p.pending.splice(0)) await pc.addIceCandidate(c).catch(() => undefined);
      if (d.type === "offer") { await pc.setLocalDescription(); void send(s.from, "answer", { description: pc.localDescription }); }
    } else if (s.payload.candidate) {
      if (!pc.remoteDescription) { p.pending.push(s.payload.candidate); return; }
      await pc.addIceCandidate(s.payload.candidate).catch((e) => { if (!p.ignoreOffer) throw e; });
    }
  } catch { /* a bad message from one side shouldn't end the call */ }
}

function syncPeers(c: CallView) {
  for (const p of c.participants) {
    if (p.id === me) continue;
    if (p.state === "joined") peerFor(p.id);
    else if (peers.has(p.id)) dropPeer(p.id);
  }
}

async function tick() {
  if (stopped || !state) return;
  const s = state;
  try {
    const r = await api.get<{ signals: { seq: number; from: string; kind: string; payload: Record<string, unknown> }[]; call: CallView }>(
      `/api/v1/chat/calls/${s.call.id}/signals`, { after: Math.max(0, seq - 50), muted: s.muted ? "1" : "0", video: s.camera ? "1" : "0", screen: s.screen ? "1" : "0" });
    if (stopped || !state) return;
    for (const sig of r.signals) { if (seen.has(sig.seq)) continue; seen.add(sig.seq); seq = Math.max(seq, sig.seq); await onSignal(sig as never); }
    const c = r.call;
    const others = c.participants.filter((p) => p.id !== me && p.state === "joined");
    let phase = state.phase;
    if (c.status === "live" && others.length && phase === "outgoing") phase = "connecting";
    patch({ call: c, phase, recording: state.recording });
    syncPeers(c);
    if (c.status === "ended" || c.status === "missed" || c.me === "left") { finish(c, c.status === "missed" ? (c.started_by === me ? "No answer." : "Missed call.") : "Call ended."); return; }
  } catch (e) {
    const code = (e as { status?: number }).status;
    if (code === 404 || code === 409) { finish(state.call, "Call ended."); return; }
  }
  timer = setTimeout(tick, document.visibilityState === "hidden" ? 1500 : 1000);
}

function begin(call: CallView, title: string, local: MediaStream, phase: LiveCall["phase"]) {
  stopped = false; seq = 0; seen = new Set(); peers = new Map();
  camTrack = local.getVideoTracks()[0] ?? null;
  set({ call, title, phase, note: null, muted: false, camera: !!camTrack, screen: false, recording: false, recordingSince: null, minimized: false, local,
        remote: {}, since: Date.now(), uploading: false });
  syncPeers(call);
  void tick();
}

/** Ring everyone in this chat. */
export async function startCall(conversationId: string, title: string, media: "audio" | "video") {
  if (state && state.phase !== "ended") throw new Error("You're already on a call. Hang up first.");
  await getConfig();
  const local = await getMedia(media === "video");
  try {
    const call = await api.post<CallView>(`/api/v1/chat/conversations/${conversationId}/calls`, { media });
    const joinedAlready = call.participants.some((p) => p.id !== me && p.state === "joined");
    begin(call, title, local, joinedAlready ? "connecting" : "outgoing");
  } catch (e) { local.getTracks().forEach((t) => t.stop()); throw e; }
}

/** Answer (or join) a call. `video` false answers with sound only. */
export async function joinCall(call: CallView, title: string, video: boolean) {
  if (state && state.phase !== "ended") {
    if (state.call.id === call.id) return;
    await hangUp();
  }
  await getConfig();
  const local = await getMedia(video);
  try {
    const c = await api.post<CallView>(`/api/v1/chat/calls/${call.id}/join`);
    begin(c, title, local, "connecting");
  } catch (e) { local.getTracks().forEach((t) => t.stop()); throw e; }
}

export async function declineCall(callId: string) {
  await api.post(`/api/v1/chat/calls/${callId}/decline`).catch(() => undefined);
}

function cleanup() {
  stopped = true;
  if (timer) clearTimeout(timer);
  timer = null;
  peers.forEach((p) => p.pc.close()); peers = new Map();
  state?.local?.getTracks().forEach((t) => t.stop());
  camTrack?.stop(); screenTrack?.stop(); camTrack = screenTrack = null;
}

function finish(c: CallView, note: string) {
  const wasRecording = !!recorder;
  if (wasRecording) void stopRecording();
  cleanup();
  if (!state) return;
  patch({ call: c, phase: "ended", note, local: null, remote: {} });
  onEnded?.(c);
  setTimeout(() => { if (state?.phase === "ended" && !state.uploading) set(null); }, wasRecording ? 15000 : 3500);
}

export async function hangUp() {
  if (!state) return;
  const id = state.call.id;
  if (recorder) await stopRecording();
  await api.post<CallView>(`/api/v1/chat/calls/${id}/leave`).then((c) => finish(c, "Call ended.")).catch(() => finish(state!.call, "Call ended."));
}

export function dismiss() { if (state?.phase === "ended" && !state.uploading) set(null); }
export function setMinimized(v: boolean) { patch({ minimized: v }); }

export function toggleMute() {
  if (!state?.local) return;
  const muted = !state.muted;
  state.local.getAudioTracks().forEach((t) => { t.enabled = !muted; });
  patch({ muted });
}

function setVideoTrack(track: MediaStreamTrack | null) {
  const local = state?.local; if (!local) return;
  local.getVideoTracks().forEach((t) => local.removeTrack(t));
  if (track) local.addTrack(track);
  peers.forEach((p) => {
    const tr = p.pc.getTransceivers().find((t) => t.sender.track?.kind === "video" || t.receiver.track?.kind === "video");
    if (tr) {
      void tr.sender.replaceTrack(track);
      if (track && (tr.direction === "recvonly" || tr.direction === "inactive")) tr.direction = "sendrecv"; // renegotiates by itself
    } else if (track) p.pc.addTrack(track, local); // the first camera in an audio call: renegotiates by itself
  });
  patch({ local: new MediaStream(local.getTracks()) });
}

export async function toggleCamera() {
  if (!state) return;
  if (state.camera) {
    camTrack?.stop(); camTrack = null;
    if (!screenTrack) setVideoTrack(null);
    patch({ camera: false });
    return;
  }
  try {
    const s = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" } });
    camTrack = s.getVideoTracks()[0];
    if (!screenTrack) setVideoTrack(camTrack);
    patch({ camera: true });
  } catch (e) { throw micError(e); }
}

export const canShareScreen = () => typeof navigator !== "undefined" && !!navigator.mediaDevices && "getDisplayMedia" in navigator.mediaDevices;

export async function toggleScreen() {
  if (!state) return;
  if (state.screen) { screenTrack?.stop(); screenTrack = null; setVideoTrack(camTrack); patch({ screen: false }); return; }
  const s = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
  screenTrack = s.getVideoTracks()[0];
  screenTrack.onended = () => { if (state?.screen) { screenTrack = null; setVideoTrack(camTrack); patch({ screen: false }); } };
  setVideoTrack(screenTrack);
  patch({ screen: true });
}

// ---- recording -------------------------------------------------------------------------------------------------------

function addToMix(uid: string, stream: MediaStream) {
  if (!mix || mix.added.has(uid) || !stream.getAudioTracks().length) return;
  try { mix.ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks())).connect(mix.dest); mix.added.add(uid); } catch { /* that person's sound isn't in the recording */ }
}

export const canRecord = () => typeof window !== "undefined" && typeof window.MediaRecorder !== "undefined" && typeof AudioContext !== "undefined";

export async function startRecording() {
  if (!state?.local || recorder) return;
  await api.post(`/api/v1/chat/calls/${state.call.id}/recording/start`);
  const ctx = new AudioContext();
  const dest = ctx.createMediaStreamDestination();
  mix = { ctx, dest, added: new Set() };
  ctx.createMediaStreamSource(new MediaStream(state.local.getAudioTracks())).connect(dest);
  peers.forEach((p, uid) => addToMix(uid, p.stream));
  const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
  recorder = new MediaRecorder(dest.stream, type ? { mimeType: type, audioBitsPerSecond: 32000 } : undefined);
  recParts = [];
  recorder.ondataavailable = (e) => { if (e.data.size) recParts.push(e.data); };
  recorder.start(1000);
  patch({ recording: true, recordingSince: Date.now() });
}

/** Stops the recording and puts it in the chat. With AI notes available they start by themselves. */
export async function stopRecording(): Promise<void> {
  const r = recorder; if (!r || !state) return;
  recorder = null;
  const callId = state.call.id;
  const seconds = state.recordingSince ? Math.round((Date.now() - state.recordingSince) / 1000) : 0;
  patch({ recording: false, recordingSince: null, uploading: true });
  const blob = await new Promise<Blob>((done) => {
    r.onstop = () => done(new Blob(recParts, { type: (r.mimeType || "audio/webm").split(";")[0] }));
    try { r.stop(); } catch { done(new Blob(recParts, { type: "audio/webm" })); }
  });
  mix?.ctx.close().catch(() => undefined); mix = null;
  try {
    if (blob.size > 0) {
      const ext = blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
      const f = new FormData();
      f.append("file", new File([blob], `call-recording.${ext}`, { type: blob.type }));
      f.append("seconds", String(seconds));
      if (config?.ai_notes) f.append("summarize", "1");
      await api.upload(`/api/v1/chat/calls/${callId}/recording`, f);
    } else {
      await api.post(`/api/v1/chat/calls/${callId}/recording/stop`).catch(() => undefined);
    }
  } finally {
    patch({ uploading: false });
    if (state?.phase === "ended") setTimeout(() => { if (state?.phase === "ended" && !state.uploading) set(null); }, 2500);
  }
}

export const othersIn = (c: CallView) => c.participants.filter((p: CallParticipant) => p.id !== me);
