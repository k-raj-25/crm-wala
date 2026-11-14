"""Voice notes recorded in the browser, made ready for WhatsApp.

WhatsApp shows an audio message as a voice note when it is Opus audio in an Ogg file. Browsers record differently:
Firefox records Ogg Opus already, Chrome / Edge / Android record Opus inside WebM, and Safari records AAC in MP4.
WebM is repacked into Ogg here without re-encoding (the Opus packets are copied as they are), so no ffmpeg or other
system tool is needed on the server. Safari's MP4 goes out as-is: WhatsApp accepts it as an audio message.
"""
from __future__ import annotations

import struct

MAX_BYTES = 10 * 1024 * 1024  # a 5-minute Opus voice note is about 1 MB; WhatsApp allows audio up to 16 MB
RECORDING_MIME = {"audio/webm", "audio/ogg", "audio/mp4", "audio/aac", "audio/mpeg"}


class NotAVoiceNote(ValueError):
    pass


def prepare(content: bytes, mime: str) -> tuple[bytes, str]:
    """Return (bytes, mime) to store and send. Raises NotAVoiceNote for anything that isn't a usable recording."""
    mime = (mime or "").split(";")[0].strip().lower()
    if mime not in RECORDING_MIME or not content:
        raise NotAVoiceNote("unsupported recording")
    if mime == "audio/webm":
        return webm_to_ogg(content), "audio/ogg"
    if mime == "audio/ogg" and not content.startswith(b"OggS"):
        raise NotAVoiceNote("not an ogg file")
    return content, mime


# ---- WebM (Matroska) reading ------------------------------------------------------------------------------------

_MASTERS = {0x18538067, 0x1F43B675, 0x1654AE6B, 0xAE, 0xA0, 0xE1}  # Segment, Cluster, Tracks, TrackEntry, BlockGroup, Audio
_UNKNOWN = -1


def _vint(b: bytes, i: int, keep_marker: bool) -> tuple[int, int]:
    if i >= len(b):
        raise NotAVoiceNote("truncated")
    first = b[i]
    n = 1
    while n <= 8 and not first & (0x80 >> (n - 1)):
        n += 1
    if n > 8 or i + n > len(b):
        raise NotAVoiceNote("bad element")
    value = first if keep_marker else first & (0xFF >> n)
    for k in range(1, n):
        value = (value << 8) | b[i + k]
    if not keep_marker and value == (1 << (7 * n)) - 1:
        value = _UNKNOWN
    return value, i + n


def _webm_opus(b: bytes) -> tuple[bytes | None, int, list[bytes]]:
    """Walk the file and pull out the Opus header (CodecPrivate), channel count and every audio packet."""
    if not b.startswith(b"\x1a\x45\xdf\xa3"):
        raise NotAVoiceNote("not a webm file")
    i, head, channels, codec, packets = 0, None, 1, None, []
    while i < len(b):
        try:
            eid, j = _vint(b, i, True)
            size, j = _vint(b, j, False)
        except NotAVoiceNote:
            break  # a recording cut off mid-element: keep what we have
        if eid in _MASTERS:
            i = j  # step inside; children follow (unknown sizes are fine this way)
            continue
        if size == _UNKNOWN:
            break
        data = b[j:j + size]
        if eid == 0x86:
            codec = data.decode("ascii", "ignore")
        elif eid == 0x63A2:
            head = data
        elif eid == 0x9F and data:
            channels = int.from_bytes(data, "big")
        elif eid in (0xA3, 0xA1) and data:
            _, k = _vint(data, 0, False)  # track number
            flags = data[k + 2] if k + 2 < len(data) else 0
            if flags & 0x06:
                raise NotAVoiceNote("laced blocks are not supported")
            if k + 3 < len(data):
                packets.append(data[k + 3:])
        i = j + size
    if codec and codec != "A_OPUS":
        raise NotAVoiceNote(f"not opus audio ({codec})")
    return head, channels, packets


# ---- Ogg writing ------------------------------------------------------------------------------------------------

def _crc_table() -> list[int]:
    t = []
    for n in range(256):
        r = n << 24
        for _ in range(8):
            r = ((r << 1) ^ 0x04C11DB7) if r & 0x80000000 else (r << 1)
        t.append(r & 0xFFFFFFFF)
    return t


_CRC = _crc_table()


def _crc(data: bytes) -> int:
    c = 0
    for x in data:
        c = ((c << 8) ^ _CRC[((c >> 24) ^ x) & 0xFF]) & 0xFFFFFFFF
    return c


def _page(packets: list[bytes], granule: int, serial: int, seq: int, flags: int) -> bytes:
    lacing = bytearray()
    for p in packets:
        lacing += b"\xff" * (len(p) // 255) + bytes([len(p) % 255])
    header = b"OggS" + struct.pack("<BBqIII", 0, flags, granule, serial, seq, 0) + bytes([len(lacing)]) + bytes(lacing)
    page = bytearray(header + b"".join(packets))
    struct.pack_into("<I", page, 22, _crc(bytes(page)))
    return bytes(page)


_FRAME_US = [10000, 20000, 40000, 60000] * 3 + [10000, 20000] * 2 + [2500, 5000, 10000, 20000] * 4


def opus_samples(packet: bytes) -> int:
    """Samples at 48 kHz in one Opus packet, from its table-of-contents byte (RFC 6716 section 3.1)."""
    if not packet:
        return 0
    toc = packet[0]
    frame = _FRAME_US[toc >> 3] * 48 // 1000
    count = toc & 3
    frames = 1 if count == 0 else 2 if count in (1, 2) else (packet[1] & 0x3F if len(packet) > 1 else 0)
    return frame * frames


def webm_to_ogg(content: bytes) -> bytes:
    head, channels, packets = _webm_opus(content)
    packets = [p for p in packets if p]
    if not packets:
        raise NotAVoiceNote("no audio in the recording")
    if not head or not head.startswith(b"OpusHead"):
        head = b"OpusHead" + struct.pack("<BBHIhB", 1, max(1, min(channels, 2)), 312, 48000, 0, 0)
    vendor = b"CRM Wala"
    tags = b"OpusTags" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", 0)
    serial = 0x43524D57
    out = [_page([head], 0, serial, 0, 0x02), _page([tags], 0, serial, 1, 0)]
    seq, granule, batch, segs = 2, 0, [], 0
    for n, p in enumerate(packets):
        need = len(p) // 255 + 1
        if batch and segs + need > 255:
            out.append(_page(batch, granule, serial, seq, 0))
            seq, batch, segs = seq + 1, [], 0
        batch.append(p)
        segs += need
        granule += opus_samples(p)
        if len(batch) >= 50 and n != len(packets) - 1:  # about a second per page, like other encoders
            out.append(_page(batch, granule, serial, seq, 0))
            seq, batch, segs = seq + 1, [], 0
    out.append(_page(batch, granule, serial, seq, 0x04))
    return b"".join(out)


def ogg_seconds(content: bytes) -> float | None:
    """Length of an Ogg Opus file from its last page's granule position (minus the pre-skip)."""
    at = content.rfind(b"OggS")
    if at < 0 or len(content) < at + 14:
        return None
    granule = struct.unpack_from("<q", content, at + 6)[0]
    pre = struct.unpack_from("<H", content, 38)[0] if content[28:36] == b"OpusHead" else 0
    return max(0.0, (granule - pre) / 48000)
