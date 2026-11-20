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
 * - Everyone's voice is measured here (a small level meter per person), so the person talking glows on every screen.
 * - Recording draws the whole call window onto a canvas in this browser (everyone's video or picture and name, who is
 *   talking, raised hands, a shared screen) with everyone's sound mixed in, and uploads it to the chat when it stops.
 *   A sound-only copy goes with it for the AI notes.
 */
import { api } from "@/lib/api";
import type { CallParticipant, CallView, ChatConfig } from "@/lib/team-chat";
import { withDuration } from "@/lib/webm-duration";

type Peer = { pc: RTCPeerConnection; polite: boolean; makingOffer: boolean; ignoreOffer: boolean; stream: MediaStream; pending: RTCIceCandidateInit[] };
export type LiveCall = {
  call: CallView; title: string; phase: "outgoing" | "connecting" | "live" | "ended"; note: string | null;
  muted: boolean; camera: boolean; screen: boolean; recording: boolean; recordingSince: number | null; minimized: boolean;
  local: MediaStream | null; remote: Record<string, MediaStream>; since: number; uploading: boolean;
  hand: boolean; speaking: Record<string, boolean>;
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
let soundRecorder: MediaRecorder | null = null;
let soundParts: Blob[] = [];
let canvasLoop: ReturnType<typeof setInterval> | null = null;
const tileVideos = new Map<string, HTMLVideoElement>();
let mix: { ctx: AudioContext; dest: MediaStreamAudioDestinationNode; added: Set<string> } | null = null;
let onEnded: ((call: CallView) => void) | null = null;

export function setCallUser(id: string) { me = id; }
export const myId = () => me;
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
    if (e.track.kind === "audio") { addToMix(uid, peer.stream); listen(uid, peer.stream); }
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
  unlisten(uid);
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
      `/api/v1/chat/calls/${s.call.id}/signals`, { after: Math.max(0, seq - 50), muted: s.muted ? "1" : "0", video: s.camera ? "1" : "0", screen: s.screen ? "1" : "0", hand: s.hand ? "1" : "0" });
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
        remote: {}, since: Date.now(), uploading: false, hand: false, speaking: {} });
  listen(me, local);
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
  stopMeter();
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
  patch({ muted, hand: muted ? state.hand : false }); // unmuting to speak puts the hand down
}

/** Raise or lower your hand: everyone sees ✋ on your tile (in the order hands went up) until you lower it or speak. */
export function toggleHand() {
  if (!state) return;
  patch({ hand: !state.hand });
  if (timer) { clearTimeout(timer); void tick(); } // tell the others now, not at the next ask
}

// ---- who is talking ------------------------------------------------------------------------------------------------------

let meter: { ctx: AudioContext; nodes: Map<string, { src: MediaStreamAudioSourceNode; an: AnalyserNode; buf: Uint8Array<ArrayBuffer>; loudAt: number }>; loop: ReturnType<typeof setInterval> } | null = null;
const LOUD = 0.035; // a voice, not room noise
const HOLD_MS = 450; // keep glowing through the small gaps between words

function listen(uid: string, stream: MediaStream) {
  if (typeof AudioContext === "undefined" || !stream.getAudioTracks().length) return;
  try {
    meter ??= { ctx: new AudioContext(), nodes: new Map(), loop: setInterval(measure, 120) };
    void meter.ctx.resume().catch(() => undefined);
    const old = meter.nodes.get(uid);
    if (old) { try { old.src.disconnect(); } catch { /* gone */ } }
    const src = meter.ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks()));
    const an = meter.ctx.createAnalyser(); an.fftSize = 512; src.connect(an);
    meter.nodes.set(uid, { src, an, buf: new Uint8Array(an.fftSize), loudAt: 0 });
  } catch { /* no glow for this person */ }
}

function unlisten(uid: string) {
  const n = meter?.nodes.get(uid); if (!n || !meter) return;
  try { n.src.disconnect(); } catch { /* gone */ }
  meter.nodes.delete(uid);
}

function measure() {
  if (!meter || !state) return;
  const now = Date.now(); const next: Record<string, boolean> = {};
  meter.nodes.forEach((n, uid) => {
    n.an.getByteTimeDomainData(n.buf);
    let sum = 0; for (let i = 0; i < n.buf.length; i++) { const v = (n.buf[i] - 128) / 128; sum += v * v; }
    if (Math.sqrt(sum / n.buf.length) > LOUD) n.loudAt = now;
    const muted = uid === me ? state!.muted : !!state!.call.participants.find((p) => p.id === uid)?.muted;
    if (!muted && now - n.loudAt < HOLD_MS) next[uid] = true;
  });
  const cur = state.speaking;
  const same = Object.keys(next).length === Object.keys(cur).length && Object.keys(next).every((k) => cur[k]);
  if (!same) patch({ speaking: next });
}

function stopMeter() {
  if (!meter) return;
  clearInterval(meter.loop);
  meter.nodes.forEach((n) => { try { n.src.disconnect(); } catch { /* gone */ } });
  void meter.ctx.close().catch(() => undefined);
  meter = null;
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

const W = 1280, H = 720, FPS = 15;
const SOUND_TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"];
const VIDEO_TYPES = ["video/webm;codecs=vp8,opus", "video/webm;codecs=vp9,opus", "video/webm", "video/mp4"];
const pickType = (list: string[]) => list.find((t) => MediaRecorder.isTypeSupported(t));

type Tile = { id: string; name: string; stream: MediaStream | null; muted: boolean; screen: boolean; hand: string | null; speaking: boolean };

function tilesNow(s: LiveCall): Tile[] {
  const others = s.call.participants.filter((p) => p.id !== me && p.state === "joined");
  return [
    // the recording is watched by others later, so it names the person who recorded rather than saying "You"
    { id: me, name: s.call.participants.find((p) => p.id === me)?.name ?? "Me", stream: s.local, muted: s.muted, screen: s.screen, hand: s.hand ? "now" : null, speaking: !!s.speaking[me] },
    ...others.map((p) => ({ id: p.id, name: p.name, stream: s.remote[p.id] ?? null, muted: p.muted, screen: p.screen, hand: p.hand ?? null, speaking: !!s.speaking[p.id] })),
  ];
}

function videoOf(t: Tile): HTMLVideoElement | null {
  const track = t.stream?.getVideoTracks().find((x) => x.readyState === "live" && x.enabled && !x.muted);
  if (!track) return null;
  let v = tileVideos.get(t.id);
  if (!v) { v = document.createElement("video"); v.muted = true; v.playsInline = true; tileVideos.set(t.id, v); }
  const cur = v.srcObject as MediaStream | null;
  if (!cur || cur.getVideoTracks()[0] !== track) { v.srcObject = new MediaStream([track]); void v.play().catch(() => undefined); }
  return v.videoWidth ? v : null;
}

const COLORS = ["#7c5cff", "#0ea5e9", "#f97316", "#10b981", "#ec4899", "#eab308", "#6366f1", "#14b8a6"];
const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("") || "?";

function roundRect(g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}

function drawTile(g: CanvasRenderingContext2D, t: Tile, x: number, y: number, w: number, h: number, i: number) {
  g.save(); roundRect(g, x, y, w, h, 14); g.fillStyle = "#0f1424"; g.fill(); g.clip();
  const v = videoOf(t);
  if (v) {
    const sw = v.videoWidth, sh = v.videoHeight; const fit = t.screen ? Math.min(w / sw, h / sh) : Math.max(w / sw, h / sh);
    const dw = sw * fit, dh = sh * fit;
    if (t.id === me && !t.screen) { g.translate(x + w, 0); g.scale(-1, 1); g.drawImage(v, (w - dw) / 2, y + (h - dh) / 2, dw, dh); }
    else g.drawImage(v, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
  } else {
    const r = Math.max(18, Math.min(w, h) * 0.17);
    if (t.speaking) { g.beginPath(); g.arc(x + w / 2, y + h / 2 - 8, r + 10, 0, Math.PI * 2); g.fillStyle = "rgba(34,197,94,0.25)"; g.fill(); }
    g.beginPath(); g.arc(x + w / 2, y + h / 2 - 8, r, 0, Math.PI * 2); g.fillStyle = COLORS[i % COLORS.length]; g.fill();
    g.fillStyle = "#fff"; g.font = `600 ${Math.round(r * 0.8)}px system-ui, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(initials(t.name), x + w / 2, y + h / 2 - 8);
  }
  g.restore();
  // name, muted mic, raised hand, and a green frame on whoever is talking
  g.font = "500 18px system-ui, sans-serif"; g.textAlign = "left"; g.textBaseline = "middle";
  const label = `${t.muted ? "🔇 " : ""}${t.name}`; const lw = Math.min(w - 24, g.measureText(label).width + 20);
  roundRect(g, x + 10, y + h - 40, lw, 30, 15); g.fillStyle = "rgba(0,0,0,0.55)"; g.fill();
  g.fillStyle = "#fff"; g.fillText(label, x + 20, y + h - 25, lw - 20);
  if (t.hand) { g.font = "28px system-ui, sans-serif"; g.textAlign = "right"; g.fillText("✋", x + w - 12, y + 26); }
  if (t.speaking) { g.save(); roundRect(g, x + 2, y + 2, w - 4, h - 4, 13); g.lineWidth = 4; g.strokeStyle = "#22c55e"; g.stroke(); g.restore(); }
}

function drawFrame(g: CanvasRenderingContext2D) {
  const s = state; if (!s) return;
  g.fillStyle = "#161c30"; g.fillRect(0, 0, W, H);
  const secs = s.recordingSince ? Math.floor((Date.now() - s.recordingSince) / 1000) : 0;
  g.fillStyle = "#fff"; g.font = "600 22px system-ui, sans-serif"; g.textAlign = "left"; g.textBaseline = "middle";
  g.fillText(s.title, 24, 30, W - 260);
  g.fillStyle = "#ef4444"; g.beginPath(); g.arc(W - 150, 30, 7, 0, Math.PI * 2); g.fill();
  g.fillStyle = "#fff"; g.font = "500 18px system-ui, sans-serif"; g.fillText(`REC ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`, W - 136, 30);
  const tiles = tilesNow(s); const top = 60, pad = 12, area = { x: pad, y: top, w: W - pad * 2, h: H - top - pad };
  const sharer = tiles.find((t) => t.screen);
  if (sharer && tiles.length > 1) { // a shared screen gets the stage, everyone else in a column beside it
    const side = Math.round(area.w * 0.22); const rest = tiles.filter((t) => t !== sharer);
    drawTile(g, sharer, area.x, area.y, area.w - side - pad, area.h, tiles.indexOf(sharer));
    const th = Math.min(area.h / rest.length - pad, side * 0.75);
    rest.forEach((t, k) => drawTile(g, t, area.x + area.w - side, area.y + k * (th + pad), side, th, tiles.indexOf(t)));
    return;
  }
  const n = tiles.length; const cols = n <= 1 ? 1 : n <= 4 ? 2 : 3; const rows = Math.ceil(n / cols);
  const tw = (area.w - pad * (cols - 1)) / cols, th = (area.h - pad * (rows - 1)) / rows;
  tiles.forEach((t, k) => {
    const r = Math.floor(k / cols), c = k % cols; const inRow = r === rows - 1 ? n - r * cols : cols;
    const off = (cols - inRow) * (tw + pad) / 2; // centre a short last row
    drawTile(g, t, area.x + off + c * (tw + pad), area.y + r * (th + pad), tw, th, k);
  });
}

export async function startRecording() {
  if (!state?.local || recorder) return;
  await api.post(`/api/v1/chat/calls/${state.call.id}/recording/start`);
  const ctx = new AudioContext();
  const dest = ctx.createMediaStreamDestination();
  mix = { ctx, dest, added: new Set() };
  ctx.createMediaStreamSource(new MediaStream(state.local.getAudioTracks())).connect(dest);
  peers.forEach((p, uid) => addToMix(uid, p.stream));
  // the picture: the call window drawn about 15 times a second
  const canvas = document.createElement("canvas"); canvas.width = W; canvas.height = H;
  const g = canvas.getContext("2d");
  const vType = typeof canvas.captureStream === "function" && g ? pickType(VIDEO_TYPES) : undefined;
  recParts = []; soundParts = [];
  if (vType && g) {
    drawFrame(g);
    canvasLoop = setInterval(() => drawFrame(g), 1000 / FPS);
    const pic = canvas.captureStream(FPS);
    recorder = new MediaRecorder(new MediaStream([...pic.getVideoTracks(), ...dest.stream.getAudioTracks()]), { mimeType: vType, videoBitsPerSecond: 900_000, audioBitsPerSecond: 48_000 });
    // AI listens to a small sound-only copy (a video would be too big for it)
    const aType = pickType(SOUND_TYPES);
    if (config?.ai_notes) {
      soundRecorder = new MediaRecorder(dest.stream, aType ? { mimeType: aType, audioBitsPerSecond: 32_000 } : undefined);
      soundRecorder.ondataavailable = (e) => { if (e.data.size) soundParts.push(e.data); };
      soundRecorder.start(1000);
    }
  } else { // this browser can't record a picture: sound only, as before
    const aType = pickType(SOUND_TYPES);
    recorder = new MediaRecorder(dest.stream, aType ? { mimeType: aType, audioBitsPerSecond: 32_000 } : undefined);
  }
  recorder.ondataavailable = (e) => { if (e.data.size) recParts.push(e.data); };
  recorder.start(1000);
  patch({ recording: true, recordingSince: Date.now() });
}

const finished = (r: MediaRecorder | null, parts: Blob[], fallback: string) => new Promise<Blob | null>((done) => {
  if (!r) { done(null); return; }
  r.onstop = () => done(new Blob(parts, { type: (r.mimeType || fallback).split(";")[0] }));
  try { r.stop(); } catch { done(new Blob(parts, { type: fallback })); }
});
const extOf = (type: string) => (type.includes("mp4") ? (type.startsWith("video") ? "mp4" : "m4a") : type.includes("ogg") ? "ogg" : "webm");

/** Stops the recording and puts it in the chat. With AI notes available they start by themselves. */
export async function stopRecording(): Promise<void> {
  const r = recorder; if (!r || !state) return;
  const sr = soundRecorder;
  recorder = null; soundRecorder = null;
  const callId = state.call.id;
  const ms = state.recordingSince ? Date.now() - state.recordingSince : 0;
  patch({ recording: false, recordingSince: null, uploading: true });
  const [rawMain, rawSound] = await Promise.all([finished(r, recParts, "video/webm"), finished(sr, soundParts, "audio/webm")]);
  if (canvasLoop) clearInterval(canvasLoop); canvasLoop = null;
  tileVideos.forEach((v) => { v.srcObject = null; }); tileVideos.clear();
  mix?.ctx.close().catch(() => undefined); mix = null;
  try {
    // write the length into the files, so players can jump to any point straight away
    const blob = rawMain && await withDuration(rawMain, ms); const sound = rawSound && await withDuration(rawSound, ms);
    if (blob && blob.size > 0) {
      const f = new FormData();
      f.append("file", new File([blob], `call-recording.${extOf(blob.type)}`, { type: blob.type }));
      if (sound && sound.size > 0) f.append("audio", new File([sound], `call-audio.${extOf(sound.type)}`, { type: sound.type }));
      f.append("seconds", String(Math.round(ms / 1000)));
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
