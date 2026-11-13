# CRM Wala — brag plan

**What it is:** A real-estate CRM where your inventory is the building itself: every tower, floor and flat drawn and coloured by status.
**Who it's for:** Realtors and builders' sales teams in India who are tired of complicated CRMs and spreadsheets.
**What sets it apart:** The building view. Tap a colour to light up just those flats, tap a flat to hold it for a client with a countdown, and see which clients fit that flat.
**Most impressive claim:** "See every flat you sell. In one glance." (their own hero line)
**Visual hook:** A dull spreadsheet of flats switches off, and a night-time tower lights up window by window in status colours.
**Real UI shown:** The building facade (night sky, slabs, frame, status colours and icons from `lib/realestate.ts`), the legend, the unit drawer ("Change status", "Hold for how long?", "For which client?"), and "Clients who may want this" matching.
**Tone:** `default` with a polished, night-glow look (the landing page's dark "noir" theme).
**Share caption:** Your flats, drawn as the building, coloured by status. That's the CRM.

**Privacy:** No real data. Client names are the fictional ones already used in the landing-page hero (`the Mehta family`, `Mr. Kapoor`, `Dr. Rao`, `Priya S.`, `Anita & Raj`). Prices and flat details are illustrative UI text.

## Identity
- Background `#03060e`, text `#f4f5fa` / `#9ea5bf`, accent `#b6a8ff`, hero gradient `#ece8ff → #b6a8ff → #f2c879`.
- Night facade: sky `#060a1d → #1b2352`, slab `#2d3450`, frame `#151a2c`.
- Status colours from `STATUS` (vacant `#2b3140`, for sale `#dc2626`, for rent `#0e7490`, on hold `#7c3aed`, booked `#2563eb`, sold `#475569`, rented `#15803d`, self occupied `#f59e0b`), each with its lucide icon.
- Inter Variable; logo mark from `@crm/ui` Logo.

## Music
120 BPM (beat 0.5s, bar 2s), D major, I–V–vi–IV (D A Bm G). Soft build for the hook, drop at 4.0s when the tower finishes lighting, groove through the highlights, kick drops out for the outro and the last chord rings to 22s. SFX in key: soft ticks on clicks, pentatonic plucks as windows light, a two-note chime when the hold is set, airy whooshes on cuts.

## Storyboard (25.0s, 1920×1080, 30fps) — v2: real app tour

| # | Time | Scene | On screen | Sound |
|---|---|---|---|---|
| 1 Hook | 0.0–3.0 | The pain | Spreadsheet of flats scrolls. **"Still selling flats from a spreadsheet?"** | Filtered pad, ticking hats, riser |
| 2 Reveal | 3.0–7.0 | The building | Night tower lights up window by window. **"See every flat you sell. In one glance."** | Plucks per window, drop at 4.0 |
| 3 Login | 7.0–9.0 | Real login page in a browser window; cursor clicks Sign in. **"Log in to your workspace."** | Click |
| 4 Leads | 9.0–11.0 | Real Leads page. **"Every lead, with the next step."** Cursor clicks Projects. | Click, page swish |
| 5 Projects | 11.0–13.0 | Real Projects page. **"Every project at a glance."** Cursor clicks Attendance. | |
| 6 Attendance | 13.0–15.0 | Real Attendance page. **"Check in. See who's in."** Cursor clicks Settings. | |
| 7 Settings | 15.0–17.0 | Real Settings page. **"Set it up your way."** Cursor clicks Welcome messages. | |
| 8 WhatsApp | 17.0–19.0 | Settings → Welcome messages (auto WhatsApp + email to new leads). **"Auto WhatsApp to every new lead."** Cursor clicks AI Assistant. | |
| 9 AI | 19.0–21.0 | Real AI Assistant page; a question is typed into the box. **"Ask in English or Hindi."** | Key ticks |
| 10 Outro | 21.0–25.0 | Tower returns, flats flip to booked/rented/sold with a live feed, then logo lockup + Start Free Trial. | Kick drops, chord rings out |

Screens are screenshots of the locally running app (demo login). Before each capture, lead names, phone numbers, the workspace name and real developer/project brands were swapped for fictional stand-ins, and one project card with a film-poster cover was removed. WhatsApp isn't connected locally, so the WhatsApp beat uses the Welcome messages settings page.
