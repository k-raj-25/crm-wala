"""Tiny SVG helpers for the CRM flow map. Every colour comes from page CSS classes so both themes work."""
from html import escape

UPDATED = "13 Nov 2026"  # bump whenever the map changes


class Fig:
    def __init__(self, fid, w, h, label):
        self.fid, self.w, self.h, self.label = fid, w, h, label
        self.back, self.parts, self.front = [], [], []

    # ---- shapes -------------------------------------------------------------------------------------------
    def band(self, x, y, w, h, title=None, cls="band"):
        self.back.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" class="{cls}"/>')
        if title:
            self.back.append(f'<text x="{x + 16}" y="{y + 24}" class="bt">{escape(title)}</text>')

    def box(self, x, y, w, h, title, sub=(), cls="neutral", dashed=False, align="left", tsize=None):
        d = ' stroke-dasharray="5 4"' if dashed else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" class="n n-{cls}"{d}/>')
        lines = [(title, "t")] + [(s, "s") for s in sub]
        lh = {"t": 16, "s": 14.5}
        total = sum(lh[c] for _, c in lines) - 3
        cy = y + (h - total) / 2 + 11
        if align == "center":
            tx, anchor = x + w / 2, "middle"
        else:
            tx, anchor = x + 12, "start"
        for text, c in lines:
            extra = f' style="font-size:{tsize}px"' if (tsize and c == "t") else ""
            self.parts.append(f'<text x="{tx}" y="{cy:.1f}" class="{c}" text-anchor="{anchor}"{extra}>{escape(text)}</text>')
            cy += lh[c]
        return (x, y, w, h)

    def pill(self, x, y, w, text, cls="neutral", h=26):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" class="n n-{cls}"/>')
        self.parts.append(f'<text x="{x + w / 2}" y="{y + h / 2 + 4}" class="p" text-anchor="middle">{escape(text)}</text>')

    def text(self, x, y, s, cls="s", anchor="start"):
        self.parts.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{escape(s)}</text>')

    def step(self, x, y, n, label):
        self.parts.append(f'<circle cx="{x + 11}" cy="{y - 4}" r="11" class="stepc"/>')
        self.parts.append(f'<text x="{x + 11}" y="{y}" class="stepn" text-anchor="middle">{n}</text>')
        self.parts.append(f'<text x="{x + 28}" y="{y}" class="ch">{escape(label.upper())}</text>')

    # ---- arrows -------------------------------------------------------------------------------------------
    def arrow(self, pts, label=None, lx=None, ly=None, cls="a", dashed=False, head=True, anchor="middle"):
        d = "M" + " L".join(f"{px},{py}" for px, py in pts)
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        mk = f' marker-end="url(#{self.fid}-ah{"" if cls == "a" else "-" + cls})"' if head else ""
        self.front.append(f'<path d="{d}" class="{cls}" fill="none"{dash}{mk}/>')
        if label:
            if lx is None:
                (x1, y1), (x2, y2) = pts[0], pts[-1]
                lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 6
            self.front.append(f'<text x="{lx}" y="{ly}" class="al" text-anchor="{anchor}">{escape(label)}</text>')

    def render(self):
        defs = "".join(
            f'<marker id="{self.fid}-ah{suf}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" class="{c}"/></marker>'
            for suf, c in (("", "ahf"), ("-a2", "ahf2"), ("-a3", "ahf3")))
        body = "\n".join(self.back + self.parts + self.front)
        return (f'<svg viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(self.label)}" '
                f'style="min-width:{min(self.w, 760)}px"><defs>{defs}</defs>\n{body}\n</svg>')
