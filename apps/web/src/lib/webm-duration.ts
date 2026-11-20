/**
 * Recordings made in the browser (MediaRecorder, WebM) don't say how long they are, so players can't show a seek bar
 * or jump to a point until they have read the whole file. This writes the length into the file's header (the
 * "Duration" field of its Info section) before it is uploaded. Anything unexpected leaves the file as it was.
 */
const INFO = 0x1549a966, SEGMENT = 0x18538067, DURATION = 0x4489, TIMECODE_SCALE = 0x2ad7b1;

function vint(b: Uint8Array, i: number, keepMarker: boolean): { value: number; len: number; unknown: boolean } | null {
  const first = b[i]; if (first === undefined || first === 0) return null;
  let len = 1; while (len <= 8 && !(first & (0x80 >> (len - 1)))) len++;
  if (len > 8 || i + len > b.length) return null;
  let value = keepMarker ? first : first & (0xff >> len);
  let allOnes = (first & (0xff >> len)) === 0xff >> len;
  for (let k = 1; k < len; k++) { value = value * 256 + b[i + k]; if (b[i + k] !== 0xff) allOnes = false; }
  return { value, len, unknown: allOnes };
}

export async function withDuration(blob: Blob, ms: number): Promise<Blob> {
  if (!/webm/.test(blob.type) || !(ms > 0)) return blob;
  try {
    const head = new Uint8Array(await blob.slice(0, 64 * 1024).arrayBuffer());
    let i = 0;
    const ebml = vint(head, i, true); const ebmlSize = ebml && vint(head, i + ebml.len, false);
    if (!ebml || !ebmlSize || ebml.value !== 0x1a45dfa3) return blob;
    i += ebml.len + ebmlSize.len + ebmlSize.value;
    const seg = vint(head, i, true); const segSize = seg && vint(head, i + seg.len, false);
    if (!seg || !segSize || seg.value !== SEGMENT || !segSize.unknown) return blob; // only a growing (live-written) segment can take a bigger header
    i += seg.len + segSize.len;
    while (i < head.length - 12) {
      const id = vint(head, i, true); const size = id && vint(head, i + id.len, false);
      if (!id || !size || size.unknown) return blob;
      const body = i + id.len + size.len;
      if (id.value === INFO) {
        if (body + size.value > head.length) return blob;
        let scale = 1_000_000;
        for (let j = body; j < body + size.value;) {
          const cid = vint(head, j, true); const cs = cid && vint(head, j + cid.len, false); if (!cid || !cs) return blob;
          const at = j + cid.len + cs.len;
          if (cid.value === DURATION) return blob; // already has one
          if (cid.value === TIMECODE_SCALE) { scale = 0; for (let k = 0; k < cs.value; k++) scale = scale * 256 + head[at + k]; }
          j = at + cs.value;
        }
        const dur = new Uint8Array(11); dur.set([0x44, 0x89, 0x88]); new DataView(dur.buffer).setFloat64(3, (ms * 1_000_000) / (scale || 1_000_000));
        const newSize = size.value + dur.length;
        const sizeBytes = new Uint8Array(8); sizeBytes[0] = 0x01; let v = newSize; for (let k = 7; k >= 1; k--) { sizeBytes[k] = v & 0xff; v = Math.floor(v / 256); }
        return new Blob([blob.slice(0, i + id.len), sizeBytes, blob.slice(body, body + size.value), dur, blob.slice(body + size.value)], { type: blob.type });
      }
      i = body + size.value;
    }
  } catch { /* leave it as recorded */ }
  return blob;
}
