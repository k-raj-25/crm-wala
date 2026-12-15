"""Builds the CRM Wala flow map: one standalone HTML file with every diagram drawn inline.

    python3 docs/flow-map/build.py                      # writes docs/flow-map/CRM-Wala-Flow-Map.html
    python3 docs/flow-map/build.py out.html --fragment  # page body only (for publishing as an Artifact)
"""
import os
import sys
from html import escape

import details as D
from lib import UPDATED
from overview import overview

HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = args[0] if args else os.path.join(HERE, "CRM-Wala-Flow-Map.html")
FRAGMENT = "--fragment" in sys.argv

CSS = """
/* Layout: one reading column for prose, diagrams break wider and scroll sideways on phones. */
:root {
  --bg: #f3f5f6; --surface: #ffffff; --ink: #14212b; --ink-2: #33424e; --muted: #5d6c78; --line: #d3dbe0;
  --accent: #0f6f68; --on-accent: #ffffff; --arrow: #66788a;
  --intake-bg: #eceffe; --intake-line: #6366f1;
  --work-bg: #e5f3fa; --work-line: #0b84c2;
  --sale-bg: #e3f5eb; --sale-line: #0b8a5c;
  --stock-bg: #f7eedd; --stock-line: #a86f17;
  --warn-bg: #fff2d6; --warn-line: #d07a06;
  --lost-bg: #fde8e8; --lost-line: #d02828;
  --owner-bg: #e9eef3; --owner-line: #4c5d70;
  --ai-bg: #f0e9fd; --ai-line: #7b3fe0;
  --stage-bg: #e1f3f1; --stage-line: #0f6f68;
  --band: #e9edf0; --band-owner: #ecf0f4; --band-work: #eef7fb; --band-stock: #faf4e8;
  --f-display: "Bricolage Grotesque", "IBM Plex Sans", system-ui, sans-serif;
  --f-body: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --f-mono: "IBM Plex Mono", ui-monospace, Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #0e151b; --surface: #15202a; --ink: #e5ecf1; --ink-2: #c3cfd8; --muted: #93a4b1; --line: #2a3843;
  --accent: #35c2b2; --on-accent: #06201d; --arrow: #8a9bab;
  --intake-bg: #1c2048; --intake-line: #8b93fb; --work-bg: #0e2838; --work-line: #3fb6f0;
  --sale-bg: #0d2c20; --sale-line: #35d095; --stock-bg: #2b2213; --stock-line: #e2a64c;
  --warn-bg: #32250c; --warn-line: #f2a01a; --lost-bg: #351616; --lost-line: #f37b7b;
  --owner-bg: #1d2832; --owner-line: #9fb0c2; --ai-bg: #251a3c; --ai-line: #ab8cfb;
  --stage-bg: #0d2a28; --stage-line: #35c2b2;
  --band: #131c23; --band-owner: #141e27; --band-work: #10202b; --band-stock: #1b1810;
  color-scheme: dark; } }
:root[data-theme="dark"] {
  --bg: #0e151b; --surface: #15202a; --ink: #e5ecf1; --ink-2: #c3cfd8; --muted: #93a4b1; --line: #2a3843;
  --accent: #35c2b2; --on-accent: #06201d; --arrow: #8a9bab;
  --intake-bg: #1c2048; --intake-line: #8b93fb; --work-bg: #0e2838; --work-line: #3fb6f0;
  --sale-bg: #0d2c20; --sale-line: #35d095; --stock-bg: #2b2213; --stock-line: #e2a64c;
  --warn-bg: #32250c; --warn-line: #f2a01a; --lost-bg: #351616; --lost-line: #f37b7b;
  --owner-bg: #1d2832; --owner-line: #9fb0c2; --ai-bg: #251a3c; --ai-line: #ab8cfb;
  --stage-bg: #0d2a28; --stage-line: #35c2b2;
  --band: #131c23; --band-owner: #141e27; --band-work: #10202b; --band-stock: #1b1810;
  color-scheme: dark; }
* { box-sizing: border-box; }
body { background: var(--bg); color: var(--ink); font: 15px/1.6 var(--f-body);
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.wrap { max-width: 1180px; margin: 0 auto; padding-block: 40px 72px; }
h1, h2, h3 { font-family: var(--f-display); text-wrap: balance; line-height: 1.15; margin: 0; }
h1 { font-size: clamp(30px, 5vw, 46px); font-weight: 700; letter-spacing: -0.02em; }
h2 { font-size: clamp(22px, 3vw, 28px); font-weight: 650; }
h3 { font-size: 19px; font-weight: 650; }
p { margin: 0; max-width: 68ch; }
.eyebrow { font: 600 12px var(--f-mono); letter-spacing: .1em; text-transform: uppercase; color: var(--accent); }
header { display: grid; gap: 14px; padding-bottom: 28px; border-bottom: 1px solid var(--line); }
.lede { font-size: 17px; color: var(--ink-2); }
.legend { display: flex; flex-wrap: wrap; gap: 8px 14px; font-size: 13px; color: var(--muted); }
.legend span { display: inline-flex; align-items: center; gap: 7px; }
.sw { width: 18px; height: 12px; border-radius: 3px; border: 1.5px solid; display: inline-block; }
.sw.intake { background: var(--intake-bg); border-color: var(--intake-line); }
.sw.work { background: var(--work-bg); border-color: var(--work-line); }
.sw.sale { background: var(--sale-bg); border-color: var(--sale-line); }
.sw.stock { background: var(--stock-bg); border-color: var(--stock-line); }
.sw.owner { background: var(--owner-bg); border-color: var(--owner-line); }
.sw.ai { background: var(--ai-bg); border-color: var(--ai-line); }
.sw.warn { background: var(--warn-bg); border-color: var(--warn-line); }
.sw.pending { background: transparent; border-color: var(--muted); border-style: dashed; }
nav.toc { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
nav.toc a { font-size: 13px; color: var(--ink-2); text-decoration: none; padding: 4px 10px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); }
nav.toc a:hover, nav.toc a:focus-visible { border-color: var(--accent); color: var(--accent); outline: none; }
section { display: grid; gap: 14px; padding-top: 44px; scroll-margin-top: 12px; }
.sec-head { display: grid; gap: 6px; }
.area { display: grid; gap: 12px; padding-top: 34px; scroll-margin-top: 12px; }
.area p { color: var(--ink-2); }
figure { margin: 0; display: grid; gap: 8px; }
.scroll { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 16px; }
.scroll svg { display: block; width: 100%; height: auto; }
#overview-fig svg { min-width: 1100px !important; }
figcaption { font-size: 13px; color: var(--muted); max-width: 80ch; }
.hint { display: none; font-size: 12px; color: var(--muted); }
@media (max-width: 800px) { .hint { display: block; } }

/* SVG parts */
svg text { font-family: var(--f-body); }
svg .t { font-size: 12.5px; font-weight: 600; fill: var(--ink); }
svg .s { font-size: 11.5px; fill: var(--muted); }
svg .p { font-size: 11.5px; font-weight: 500; fill: var(--ink); }
svg .bt { font-size: 13px; font-weight: 700; fill: var(--ink); }
svg .ch { font-family: var(--f-mono); font-size: 11px; font-weight: 600; letter-spacing: .08em; fill: var(--muted); }
svg .stepc { fill: var(--accent); }
svg .stepn { font-size: 12px; font-weight: 700; fill: var(--on-accent); }
svg .al { font-size: 11px; font-weight: 500; fill: var(--ink-2); paint-order: stroke; stroke: var(--surface); stroke-width: 4px; stroke-linejoin: round; }
svg .a { stroke: var(--arrow); stroke-width: 1.6; }
svg .a2 { stroke: var(--sale-line); stroke-width: 2; }
svg .lane { stroke: var(--line); stroke-width: 1.2; stroke-dasharray: 3 5; }
svg .ahf { fill: var(--arrow); }
svg .ahf2 { fill: var(--sale-line); }
svg .ahf3 { fill: var(--arrow); }
svg .n { stroke-width: 1.4; }
svg .n-intake { fill: var(--intake-bg); stroke: var(--intake-line); }
svg .n-work { fill: var(--work-bg); stroke: var(--work-line); }
svg .n-sale { fill: var(--sale-bg); stroke: var(--sale-line); }
svg .n-stock { fill: var(--stock-bg); stroke: var(--stock-line); }
svg .n-warn { fill: var(--warn-bg); stroke: var(--warn-line); }
svg .n-lost { fill: var(--lost-bg); stroke: var(--lost-line); }
svg .n-owner { fill: var(--owner-bg); stroke: var(--owner-line); }
svg .n-ai { fill: var(--ai-bg); stroke: var(--ai-line); }
svg .n-stage { fill: var(--stage-bg); stroke: var(--stage-line); }
svg .n-neutral { fill: var(--surface); stroke: var(--line); }
svg .n-pending { fill: var(--surface); stroke: var(--muted); }
svg .band { fill: var(--band); }
svg .band-owner { fill: var(--band-owner); }
svg .band-work { fill: var(--band-work); }
svg .band-stock { fill: var(--band-stock); }

/* Do this next ladder */
ol.ladder { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 8px; counter-reset: r; }
ol.ladder li { counter-increment: r; display: grid; grid-template-columns: 26px 1fr; gap: 2px 10px; align-items: start; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; font-size: 14px; min-width: 0; }
ol.ladder li::before { content: counter(r); font: 600 12px var(--f-mono); color: var(--muted); padding-top: 2px; grid-row: span 2; }
ol.ladder b { font-weight: 600; }
.u { justify-self: start; font: 600 11px var(--f-mono); letter-spacing: .04em; text-transform: uppercase; padding: 1px 7px; border-radius: 999px; border: 1px solid; }
.u.now { color: var(--lost-line); background: var(--lost-bg); }
.u.overdue { color: var(--warn-line); background: var(--warn-bg); }
.u.today { color: var(--work-line); background: var(--work-bg); }
.u.soon { color: var(--intake-line); background: var(--intake-bg); }
.u.later { color: var(--muted); background: var(--surface); }
.u.none { color: var(--sale-line); background: var(--sale-bg); }

/* Roles table */
.tbl { overflow-x: auto; border: 1px solid var(--line); border-radius: 14px; background: var(--surface); }
table { border-collapse: collapse; width: 100%; font-size: 14px; min-width: 720px; }
th, td { padding: 9px 12px; text-align: left; border-bottom: 1px solid var(--line); vertical-align: top; }
thead th { font: 600 12px var(--f-mono); letter-spacing: .06em; text-transform: uppercase; color: var(--muted); background: var(--band); }
tbody tr:last-child td { border-bottom: 0; }
td.y { color: var(--sale-line); font-weight: 600; }
td.n { color: var(--muted); }

/* Lists of cards */
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 10px; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; display: grid; gap: 4px; align-content: start; min-width: 0; }
.card h4 { margin: 0; font-size: 15px; font-weight: 600; }
.card p { font-size: 13.5px; color: var(--muted); }
.card .tag { justify-self: start; font: 600 11px var(--f-mono); color: var(--warn-line); background: var(--warn-bg); padding: 1px 7px; border-radius: 999px; }
.card.pending { border-style: dashed; }
ul.plain { margin: 0; padding-left: 20px; display: grid; gap: 6px; max-width: 80ch; color: var(--ink-2); }
footer { margin-top: 48px; padding-top: 18px; border-top: 1px solid var(--line); font-size: 13px; color: var(--muted); }
@media (prefers-reduced-motion: reduce) { * { scroll-behavior: auto !important; } }
html { scroll-behavior: smooth; }
"""


def fig(svg, caption, fid=None):
    i = f' id="{fid}"' if fid else ""
    return (f'<figure{i}><div class="scroll">{svg}</div><span class="hint">Swipe sideways to see the whole diagram.</span>'
            f'<figcaption>{caption}</figcaption></figure>')


def area(aid, title, text, body):
    return f'<div class="area" id="{aid}"><h3>{escape(title)}</h3><p>{text}</p>{body}</div>'


LADDER = [
    ("Accept or reject this enquiry", "portal lead waiting for review", "now"),
    ("Reply on WhatsApp", "they messaged and nobody replied", "now"),
    ("Call them back", "their call was missed", "now"),
    ("Call now", "new enquiry, no call yet (aim: 15 min)", "now"),
    ("Confirm today's visit", "send location and a reminder", "today"),
    ("Note how the site visit went", "visit still marked scheduled", "overdue"),
    ("Get a booking decision", "the flat hold is about to end", "now"),
    ("Follow up on the site visit", "visited, nobody spoke since (24 h)", "today"),
    ("Do the overdue to-do", "a task is past due", "overdue"),
    ("Follow up", "a planned follow-up is due", "overdue"),
    ("Do today's to-do", "a task is due today", "today"),
    ("Try again, or send a WhatsApp", "last call wasn't answered", "soon"),
    ("Ask about budget or size", "the CRM can't suggest flats yet", "soon"),
    ("Site visit coming up", "send a reminder the day before", "later"),
    ("Book a site visit", "interested but hasn't seen a flat", "soon"),
    ("Re-engage", "no contact for 7 days", "soon"),
    ("Set the next follow-up", "nothing is planned", "soon"),
    ("On track", "next follow-up already set", "none"),
]

ROLES = [
    ("Work leads, clients, deals, tasks, visits", "y", "y", "y", "y", "n:read only"),
    ("See every lead", "y", "y", "n:their team's, unless the owner changes it", "n:their own and unassigned, unless the owner changes it", "n:unassigned only"),
    ("Delete records", "y", "y", "y", "n", "n"),
    ("Convert leads, close deals", "y", "y", "y", "y", "n"),
    ("Change pipelines and automations", "y", "y", "y", "n:view", "n:view"),
    ("Import data", "y", "y", "y", "n", "n"),
    ("Export data, read reports", "y", "y", "y", "y", "n:reports only"),
    ("Connect integrations", "y", "y", "y", "n", "n"),
    ("Invite people, change roles", "y", "y", "n", "n", "n"),
    ("See clients' full phone numbers", "y", "y", "n:reveal one, logged", "n:masked", "n:masked"),
    ("Call clients", "y", "y", "y", "y", "n"),
    ("Hand over a live call", "y:to anyone", "y:to anyone", "y:to their manager", "y:to their manager", "n"),
    ("Add and renew rent agreements", "y", "y", "y:their team's", "y:their own", "n"),
    ("Use the AI assistant", "y", "y", "y", "y", "n"),
    ("Change how the CRM looks for everyone", "y", "n:own view, if the owner allows", "n:own view, if the owner allows", "n:own view, if the owner allows", "n:own view, if the owner allows"),
    ("Send WhatsApp campaigns, write templates", "y", "n", "n", "n", "n"),
    ("Billing and deleting the company", "y", "n", "n", "n", "n"),
]


def roles_table():
    rows = []
    for cap, *cells in ROLES:
        tds = []
        for c in cells:
            kind, _, note = c.partition(":")
            mark = "Yes" if kind == "y" else "No"
            tds.append(f'<td class="{kind}">{escape(note[:1].upper() + note[1:]) if note else mark}</td>')
        rows.append(f"<tr><th scope=\"row\">{escape(cap)}</th>{''.join(tds)}</tr>")
    head = "".join(f"<th>{h}</th>" for h in ("Can they…", "Owner", "Admin", "Manager", "Sales rep", "Viewer"))
    return f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def ladder():
    lis = "".join(f'<li><b>{escape(t)}</b><span class="u {u}">{u if u != "none" else "on track"}</span>'
                  f'<span style="grid-column:2;color:var(--muted);font-size:13px">{escape(why)}</span></li>' for t, why, u in LADDER)
    return f'<ol class="ladder">{lis}</ol>'


def cards(items, pending=False):
    out = []
    for it in items:
        t, p = it[0], it[1]
        tag = f'<span class="tag">{escape(it[2])}</span>' if len(it) > 2 else ""
        out.append(f'<div class="card{" pending" if pending else ""}">{tag}<h4>{escape(t)}</h4><p>{p}</p></div>')
    return f'<div class="cards">{"".join(out)}</div>'


# Order and tags follow the sidebar's sections (apps/web/src/lib/nav.ts): Home on top, Settings at the bottom.
MENU = [("Home", "Dashboard for Team or Me: key numbers strip, Do this next and Today's Focus beside inventory, then charts, first-call speed, My Day."),
        ("Daily Plan", "Today's tasks and follow-ups for the person signed in. When Work is folded, its number shows on the Work heading.", "Work"),
        ("Inbox", "Emails sent and received through the CRM.", "Work"), ("Calendar", "Site visits, meetings and follow-ups.", "Work"),
        ("Attendance", "Check in and out, leave, register, team locations.", "Work"),
        ("Leads", "Every enquiry; filters (including location and project), Do next column, Awaiting review.", "Sales"), ("Clients", "People who became clients, with full history.", "Sales"),
        ("Pipeline", "Deals as cards on a board; drag between stages. A card shows the client's site-visit feedback status.", "Sales"),
        ("Visit feedback", "Client feedback after every site visit: pending, follow-up required and completed, with reminders sent; owner and admins edit the suggested questions.", "Sales"),
        ("Campaigns", "Owner only: WhatsApp campaigns to many buyers, templates, daily limit and sending hours.", "Sales"),
        ("Projects", "Societies, towers and flats, drawn as a building; details in a popup. Filter by location; bulk upload and compare from here.", "Properties"),
        ("Inventory", "Every flat from every project in one list, filtered by location, project, status, size and budget.", "Properties"),
        ("Builders", "Companies: developers and firms linked to clients and deals.", "Properties"),
        ("Rentals", "Rent agreements, those ending soon first; renew or mark not renewing.", "Properties"),
        ("Reports", "13 reports, CSV and PDF export, scheduled emails.", "Insights"), ("Activities", "The full timeline of everything that happened.", "Insights"),
        ("AI Assistant", "Chat that reads your data and proposes changes.", "Tools"), ("Automations", "When X happens, do Y.", "Tools"),
        ("Integrations", "WhatsApp, Exotel or Twilio calling, 99acres, Google, Slack, webhooks and more.", "Tools"),
        ("Help", "At the bottom of the menu (More on a phone): the step-by-step guide, a chat that answers how-to questions, the tour, try-its and Training."),
        ("Settings", "Pinned at the bottom of the menu. Profile, appearance and language (theme, text size, sunlight mode, the language of the screens), security, install the app, team, roles, lead assignment, lead visibility (owner), welcome messages, first-call speed, quiet leads, training (owner), motivation and monthly targets, rent reminders, statuses, pipelines, email, AI, attendance, reminders, import and export, audit log, billing.")]

PENDING = [("Promise ledger", "Reps record promises made to a buyer (free parking, discount); a manager approves; they print on the booking form PDF. Plugs into step 3 and Deals.", "PR #19"),
           ("Lead leakage radar", "Owner page that spots leads leaving with a rep (lost leads that came back, unusual number reveals) and a Monday report. Plugs into the owner band.", "PR #20"),
           ("Visit recap", "After a site visit, the client gets a WhatsApp page with the flats seen, photos, prices and a Hold button. Plugs into site visits.", "PR #21"),
           ("Family and NRI mode", "Family members on a buyer, messages in their language and time zone, AED/USD prices, video walkthroughs.", "PR #22"),
           ("Airline-style pricing", "Demand colours on the tower and price rise / cut suggestions the owner can apply and undo.", "PR #23"),
           ("CRM inside WhatsApp", "Reps update the CRM by WhatsApp text or voice with confirm buttons; 9 AM plan and new-lead alerts.", "PR #24"),
           ("NoBroker intake", "NoBroker enquiry emails in the owner's inbox become leads every 15 minutes.", "PR #53")]

CHANGES = [
    ("15 Dec 2026", "Easier to find flat extras. Custom fields moved from the Leads group to Workspace in Settings. When the owner edits a flat, the Extras box always shows, with an Add a field (or Add or change fields) link that opens Custom fields in a new tab on the Flats tab with that flat's size picked, and the new field shows when they come back. A size with no extras in a project's Edit details has the same link."),
    ("3 Dec 2026", "Quiet leads: the owner picks a number of days (7 to 30) and a day of the week in Settings, Quiet leads. On that day each sales rep gets a pop-up with their own leads that have had no answered call, no site visit and no note saying the client is interested for that long, and can tick them and mark them as dead leads (Lost) in one go. New enquiries nobody has contacted yet are never listed."),
    ("3 Dec 2026", "Feedback after a site visit. Marking a site visit done now opens a short feedback survey for the sales rep, tied to the client, project, flat and rep, with a Collect feedback task in Today's Plan. "
                   "It asks for a star rating, the property and location, likes and dislikes, buy or rent, concerns, the client's next step and the team's suggested questions, and can take the client's signature or a photo. "
                   "A next follow-up date books a follow-up task. Reps get a gentle reminder until it is filled in. The new Visit feedback page and the deal's pipeline card show Feedback Pending, Follow-up Required or Feedback Completed."),
    ("16 Nov 2026", "The AI assistant now covers the rest of the CRM's set-up. Anyone can ask it to change their own settings (light or dark, text size, language, notifications, profile); "
                    "owners and admins can ask for any company settings page (first-call clock, lead visibility, celebrations and targets, rent reminders, campaign sending rules, company details, look and language), "
                    "deal pipelines and stages, automations (when this happens, do these steps), custom fields, teams and custom roles. Rows pasted from Excel are imported like Settings > Import, "
                    "and it can find duplicate leads or clients and merge them. Own settings are saved at once in Voice with Undo; imports, merges and deletes always need a tap."),
    ("16 Nov 2026", "The CRM is now light on the computer: the moving pictures pause while you are in another tab or app, the drifting background light moves in small steps, "
                    "and the sound for reminders and won deals only wakes when it plays. A video in another tab no longer stutters while the CRM is open."),
    ("16 Nov 2026", "The owner can now run WhatsApp campaigns through the AI assistant: make one with an approved template, its blanks (like first name or project) and who gets it "
                    "(leads or clients, status, source, project, area, tags, rep, BHK, budget), save it as a draft, send it now or schedule it, then pause, resume, cancel, copy or delete it, "
                    "and ask how campaigns did. The card shows how many people get it and roughly what it costs, and sending always needs a tap. "
                    "Anyone can also ask it to record that a client agreed to WhatsApp offers or asked to stop."),
    ("16 Nov 2026", "Owners and admins can now ask the AI assistant to change settings: attendance (office hours, grace, weekly off, leave a year, holidays), reminder pop-ups, "
                    "how new leads are assigned and to whom, welcome messages, tags (add, rename, recolour, delete) and lead statuses (add, rename, remove one no lead uses), "
                    "and the team: invite someone with a role, change a role or team, turn access off or back on, withdraw an invite or remove someone. "
                    "Each is a card using the Settings screens' own rules; settings changes can be undone, while invites, turning access off, removing someone and deleting a tag always need a tap."),
    ("16 Nov 2026", "The AI assistant can now share with buyers: send a lead or client the society page, a comparison PDF of 2 to 4 societies or several flats, or an approved WhatsApp template with its blanks filled in. "
                    "When the client wrote in the last 24 hours the link or PDF goes from the company WhatsApp number; otherwise the card gives a WhatsApp button with the message ready to send from the person's own phone, or the assistant offers a template. "
                    "Email goes from the company email. All of these always wait for a tap on Approve, even in Voice."),
    ("16 Nov 2026", "The AI assistant can now look after properties too: add a rent agreement, renew it (new end date and rent), mark it as not renewing or edit it, and list the ones ending soon; "
                    "add a project with its first tower and flats, edit a project's details and amenities, add a tower, add floors on top, add a single flat and edit a flat's size, area or facing; "
                    "and delete a rent agreement, project or flat. New agreements and small edits are saved at once in Voice; renewals, new projects, towers and floors ask first, and deletes always need a tap."),
    ("15 Nov 2026", "The AI assistant, by voice or text, can now do much more of what people do on the screens, always within their own role: check in and out (with the device's location when the company asks), "
                    "apply for or cancel their own leave, approve or turn down their team's leave, fix a teammate's attendance, add and edit clients, create deals and move them, including won or lost, "
                    "send a WhatsApp message or an email, call a lead or client through the company number, and delete a lead, client, deal, task, note or site visit. "
                    "Its own leave, check-ins and new entries are saved at once in Voice; messages, deletes and leave approvals always wait for a tap. It can also read your leave balance and the team's attendance. "
                    "When it can't do something itself, it now says why instead of only offering a link. Check-ins, check-outs and leave now also appear in the audit log, marked when the AI did them."),
    ("15 Nov 2026", "The left menu is now grouped: Home on top, Settings pinned at the bottom, and five sections in between: Work (Daily Plan, Inbox, Calendar, Attendance), Sales (Leads, Clients, Pipeline, Campaigns), "
                    "Properties (Projects, Inventory, Builders, Rentals), Insights (Reports, Activities) and Tools (AI Assistant, Automations, Integrations). The More fold is gone. "
                    "Only one section is open at a time; opening another closes the first. The section holding the page you are on opens by itself, and each person's open section is remembered on their device. "
                    "Everyone sees the same sections; pages someone can't open are still hidden, and a section with nothing left in it is hidden too. A folded Work section shows the Daily Plan count on its heading. "
                    "The phone's More sheet uses the same sections. Nothing is stored on the server."),
    ("15 Nov 2026", "When a template carries a PDF or photo, the file list in the chat greys out files whose saved copy is gone from the server (\"lost from storage\") so they can't be picked, and a send that hits one says so next to the Upload button."),
    ("15 Nov 2026", "Home dashboard tidied up: the eight key numbers now sit in one strip at the top (two rows on smaller screens), Do this next and a slimmer Today's Focus sit on the left with Your inventory beside them, and the charts follow in an even three-column grid. "
                    "Recent activity sits beside the sales forecast and scrolls inside its card. Nothing was removed; Team/Me, 7d/30d/90d, My month and Customize work as before."),
    ("15 Nov 2026", "The WhatsApp chat's template panel now closes by itself after a template is sent and always has a close (X) button. When only templates are allowed (more than 24 hours since the buyer wrote), the chat shows a \"Send a template\" button instead of keeping the panel open."),
    ("15 Nov 2026", "The \"Send a template\" list in a buyer's WhatsApp chat now shows every approved template, including CRM-written offers with a photo or PDF at the top; it asks for that file (the one Meta approved it with by default, or another one on the lead, or a new upload). "
                    "Templates that can't go to this person stay in the list with the reason: Marketing templates are refused for someone who asked to stop offers."),
    ("15 Nov 2026", "WhatsApp campaigns can now go to people the owner picks by hand from the CRM (search, filters, tick a page or everyone that matches) and to an uploaded CSV or Excel list of numbers, on top of or instead of the filters. "
                    "An uploaded list is checked first: good numbers, rows that can't be used and why, and repeats. Consent rules still apply; new numbers only count when their row says yes or the owner confirms the whole list agreed, and they are saved as clients tagged \"campaign upload\" at launch."),
    ("15 Nov 2026", "When Meta blocks the WhatsApp account as a whole (API access blocked, a missing permission, a policy block, a locked account or a payment problem), the send error now says which, and what to do in Meta. "
                    "The WhatsApp card in Integrations shows the same warning, running campaigns pause instead of failing every message, and the warning clears by itself once a message goes through again."),
    ("15 Nov 2026", "Fixed: WhatsApp stickers and photos received a day earlier said \"No longer available. WhatsApp keeps files for about 30 days.\" The CRM showed that for any refusal from Meta. "
                    "Now only a file over about 28 days old is called expired; otherwise the bubble gives the real reason (access token expired, Meta blocked access, a missing permission, "
                    "or WhatsApp not reachable) with a retry arrow, and photos and stickers try again by themselves when the chat opens, so they appear once the WhatsApp connection is fixed. "
                    "An expired token also flags WhatsApp for reconnecting in Integrations. No new data is stored."),
    ("15 Nov 2026", "Inventory gets a Filters button like Leads: project stage and type, tower (once one project is picked), unit type, facing, price and rent ranges, area, floor, "
                    "how long a flat has sat in its status, and custom project fields. Each one shows as a chip with an x; the Budget pill and the price max are one setting. "
                    "Its list is now a table with a Columns button (facing, unit type, rent, held for and more), remembered per person in their browser. No new data is stored."),
    ("15 Nov 2026", "Voice assistant basics: start talking while it speaks and it stops and listens; buttons under the sphere stop it talking and mute the microphone. "
                    "It answers in a woman's voice where the device has one, and Hinglish joins English, Hindi and Punjabi, with replies in the language picked. "
                    "Every time it opens a new conversation starts, and earlier voice conversations, with the tables they showed, can be read under History on the AI Assistant page, marked with a mic."),
    ("15 Nov 2026", "The Leads list no longer shows the phone number under each lead's name, on a big screen or a phone; it shows the email there when there is one. The Phone column can still be turned on in Columns, and who may see full numbers has not changed."),
    ("15 Nov 2026", "The AI assistant can now be talked to, and Voice is its default. It opens as a sphere of dots in the middle of the screen, listens straight away in English, Hindi or Punjabi, "
                    "answers aloud and shows the result right there: tables, one record's details, figures and charts. New leads, tasks, notes, calls and site visits, and small edits to a lead or task, are saved at once and shown with Undo; "
                    "important changes are asked first, and changes to many leads still need a tap on Approve. Everything the AI creates or changes now carries an AI mark on leads, tasks and notes. "
                    "Each person picks Voice or Text as their default in Settings, AI assistant. Both assistants can also read recent calls and activity, mark a task done or move it, "
                    "and move, cancel or complete a site visit. No new paid service is used."),
    ("14 Nov 2026", "A finished WhatsApp campaign's page keeps refreshing for three days, so read and delivered receipts that arrive later show up without reloading. The Read figure explains that people with read receipts off never count as read, and a campaign with no receipts at all after ten minutes warns that WhatsApp isn't reaching the CRM's webhook."),
    ("14 Nov 2026", "Someone already signed in who opens the Sign in, Sign up or Forgot password page now goes straight to their dashboard (or to company setup for an owner who hasn't finished it, or to the page a ?next= link asked for). The server checks the sign-in before the form is drawn; a stale or expired sign-in just shows the form. Sign out still lands on Sign in."),
    ("14 Nov 2026", "The \"Meta may treat this as Marketing\" warning on Update templates now appears only when the template actually breaks one of Meta's rules (an offer, price pitch, "
                    "book-now push, urgency, launch, invite, chasing a quiet buyer, greeting, one-time code, or a sales button or link). Picking Update on a new or plain template shows nothing."),
    ("14 Nov 2026", "Campaign cost estimates now say how much GST they include and show the amount before GST too. The owner can change the GST % in Campaigns, Settings (18% by default)."),
    ("14 Nov 2026", "Writing a WhatsApp template as an Update (Meta's Utility) now warns, as you type, when it reads like marketing: offers or discounts, price pitches, \"book now\", urgency, launches, "
                    "event invites, chasing quiet buyers, greetings, one-time codes, sales buttons or links, ad-style emojis and capitals, or no mention of the buyer's own visit, booking or payment. "
                    "The yellow box says why Meta may move it to Marketing (costs more, only reaches buyers who allowed offers) and offers Make it Marketing. It never stops saving. "
                    "The rules follow Meta's template categorization guide and read English, Hinglish, Hindi and Punjabi wording."),
    ("14 Nov 2026", "In the WhatsApp chat, your own sent messages now say You above the bubble instead of your name. Colleagues' messages still show their names, and Automation and Campaign are unchanged. The Activity timeline is unchanged."),
    ("14 Nov 2026", "In the WhatsApp chat, every message sent from the company number now has the sender's name in small text just above the bubble: your own name, a colleague's, Automation, or Campaign and its name. Before, only colleagues' names showed, and only on the first message of a run."),
    ("14 Nov 2026", "Twilio calling: next to Exotel, the owner can now connect Twilio in Integrations (only one is on at a time; connecting the other switches calling over). "
                    "With just the Account SID, Auth Token and Twilio number, the CRM sets up the number and browser calling in Twilio itself. The owner picks how the team talks: "
                    "ring their mobile, then the client (like Exotel), or talk in the CRM with a headset or the computer's microphone, where callbacks ring in the open CRM tab. "
                    "Logging, recordings, callbacks, the fallback person, hand-overs and the first-call clock work the same; with Twilio a hand-over rings the colleague straight away. "
                    "Indian caveats are shown honestly: clients see a non-Indian number, and Indian Twilio numbers need KYC."),
    ("14 Nov 2026", "Sending a flat's photo or file on WhatsApp no longer fails with a vague \"something went wrong\". The message now says why: the client isn't on the allowed list of Meta's test number, "
                    "the file is missing from storage and must be uploaded again, the WhatsApp connection needs reconnecting, or WhatsApp rejected the file. "
                    "Outside the 24-hour window a photo goes out as a document under the brochure template, which Meta accepts."),
    ("14 Nov 2026", "The lead page has a new layout: a bar with Home / Leads / name, a Lead actions menu and a blue Stage button; a tinted header with the name, warmth and score, first-call time, what they want, area, source, last WhatsApp message, follow-up and owner, beside big Call lead and green Reply on WhatsApp buttons (with a count of their messages waiting for a reply). Below, tabs on the left (Activities with the green Do this next card and the latest activity as cards or the full log, then Matches, WhatsApp, Summary and the rest) and, on the right, Lead Profile & Requirements and Notes & Follow-ups with a Speak button for quick spoken notes. The actions column down the right edge is gone; everything it held is in the header or Lead actions. "
                    "Nothing a rep can do, or who may do it, has changed, and phone numbers stay hidden the same way."),
    ("14 Nov 2026", "Fixed: a WhatsApp photo or sticker that showed once could later say \"Something went wrong on our side\". The CRM's saved copy had been deleted from the server's disk "
                    "(a server that keeps uploads on its own disk loses them on every deploy or restart). Now, when the saved copy is missing, opening it fetches it again from WhatsApp "
                    "while Meta still has it (about 30 days); otherwise the bubble says plainly that the copy is gone. The local uploads folder is also always backend/uploads now, "
                    "whichever folder the server was started from."),
    ("14 Nov 2026", "Reps can now send WhatsApp voice notes from the chat: press the green mic when the message box is empty, speak, and press send (the bin throws it away). "
                    "Chrome, Edge and Android recordings are repacked on the server into the Ogg Opus format WhatsApp uses for voice notes, without re-recording and without any extra server software; "
                    "Firefox already records that way; Safari's recording goes as an audio file. Voice notes go only inside the 24-hour window and stop at 5 minutes. "
                    "Voice typing (speak and it types) moved to a small speaking-head button inside the message box."),
    ("14 Nov 2026", "Photos, videos, stickers, voice notes and documents that clients send on WhatsApp now show in the chat bubble instead of just the words [Photo] or [Sticker]. "
                    "Meta only sends the CRM an ID for each file, so the CRM now downloads the file from Meta straight away and keeps it with the lead or client (it also appears on their Files). "
                    "Press a photo to see it big and download it; videos and voice notes play when pressed; documents download. Only people who can see that lead can open its files. "
                    "Files over 25 MB, unusual file types and files Meta no longer has (after about 30 days) show a note saying why. Photos and brochures you send now show as a picture or file card too. "
                    "Files received before this change can't be brought back."),
    ("14 Nov 2026", "The WhatsApp tab on a lead or client now looks like a real WhatsApp chat: a header with their photo initials, name, number, search and a menu; a doodle wallpaper; their messages in white or dark grey on the left and yours in green on the right with small tails; the clock time (like 2:09 pm) and grey or blue ticks inside each bubble; Today / Yesterday separators; centred notice pills; templates as a bubble with a bold title and grey footer; and a bottom bar with attach (templates), emoji, the message box and mic or send. Your own messages no longer say You. Sending and receiving work exactly as before."),
    ("14 Nov 2026", "The website now has a Privacy Policy page at /privacy, open to anyone without logging in. It is linked from the website footer, the sign-in and sign-up pages, and Help. It explains what is collected, which providers get data (WhatsApp, Exotel or Twilio, company email, AI keys, portals), how long it is kept, security and people's rights. The company name, address and privacy email are placeholders to fill in before launch."),
    ("13 Nov 2026", "Check for updates (Settings, Install the app) no longer says Couldn't check right now when you are online. It now also works before the app has finished starting up and in browsers that run without the app's background helper, and only shows that message when the server really can't be reached."),
    ("13 Nov 2026", "More where-to-find tips: the small i now also sits beside the Exotel, 99acres, Slack and webhook fields on Integrations, and in Settings beside the company email fields (with app password steps for Google, Microsoft and Zoho), the AI key and model boxes, the welcome WhatsApp template and the logo link. Nothing else changes."),
    ("13 Nov 2026", "Connect WhatsApp Business now has a small i beside each of its four fields (Phone number ID, WhatsApp Business Account ID, Access token, App secret). Hover, tap or tab to it and a note says exactly where to find that value in Meta for Developers. Nothing else changes."),
    ("11 Nov 2026", "Tables now use the full width of the screen (Leads, Clients, Builders, Inventory, Projects list, Reports, Attendance, the Team and other table pages in Settings, and every table in the admin console) and their rows are shorter, "
                    "so more fit on screen without looking cramped. Long names are cut short instead of making a row taller. No records change."),
    ("11 Nov 2026", "AI assistant errors are now honest. When a company's own AI key is connected and the provider's reply can't be used (empty answer, blocked answer, a model that isn't available), the assistant says which provider and model had the problem and what to do, instead of a bare \"Something went wrong\". A saved key that can't be read is reported the same way, never quietly answered in basic mode. Basic mode appears only when no key is connected."),
    ("11 Nov 2026", "Who sees which lead: a rep now sees only the leads assigned to them plus the unassigned ones. The owner chooses in Settings, Lead visibility how much managers and sales reps see "
                    "(own and unassigned, their team and unassigned, or every lead); the owner and admins always see everything. It holds on the Leads list, search, exports, reports, the lead page and direct links, "
                    "notes, tasks and files on a lead, WhatsApp, calls and the AI assistant. No records change; existing reps now see only their own and unassigned leads until the owner widens it."),
    ("11 Nov 2026", "Do this next no longer uses red dots or red and amber colours. Each step has a small icon for its kind (phone for a call, chat bubble for WhatsApp, calendar for a visit, clock for a follow-up, tick list for a to-do) on the leads list, the lead page and Home. A to-do whose words say call, WhatsApp, email or visit gets that icon too, so \"Call Priya within the hour\" shows a phone. Nothing about how steps are picked has changed."),
    ("11 Nov 2026", "The lead view now shows only what matters at a glance: Lead details and Requirements are short summaries with Show all, long lists of areas and tags show three and a +more count, "
                    "and Visits, Lead summary, Flats that fit and Societies to suggest start closed and open with one click. Nothing was removed and no records change."),
    ("8 Nov 2026", "Opening a lead now slides a panel in from the right over the list instead of going to a new page, with the details, activity, follow-ups, visits and quick actions all in one view; "
                   "Edit is a side drawer with three tabs. Direct links still open the full page."),
    ("8 Nov 2026", "Columns button on every table: show or hide columns, search them, reset to the usual ones or select all. Remembered per person per table on that device; no records change."),
    ("7 Nov 2026", "In My month, the small i that reveals the amounts is now an eye icon."),
    ("6 Nov 2026", "The Filters panel on Leads, Deals and Clients is now wide and short: filters sit side by side in columns so they all fit without scrolling, "
                   "and stack in one scrolling list on phones. Picking a Tag in Filters no longer shows an error."),
    ("6 Nov 2026", "WhatsApp campaigns: the owner writes templates in the CRM, sends Meta-approved offers to many buyers at once with filters, "
                   "a daily limit, sending hours and a schedule, and sees sent, read and replied. Every lead and client has a WhatsApp offers setting; STOP replies are honoured."),
    ("5 Nov 2026", "Phone app: the CRM can be installed on phones and computers (Settings, Install the app). It opens full screen from the home screen, "
                   "shows a You're offline page with no internet, offers Refresh when a new version is out, never keeps client data on the phone, "
                   "and signing out clears what the phone was holding."),
    ("5 Nov 2026", "My month moved from a Home card to a gold button next to Customize, with a progress bar to the target. Amounts in it show as ₹ ••••• "
                   "until the eye icon is pressed, then for 5 seconds as the full figure. The leaders list shows active leads, deals closed and hot leads instead of money."),
    ("5 Nov 2026", "Training workspace: people the owner asks now train in their own practice copy of the CRM with made-up leads, flats and tasks, "
                   "opened by itself at first sign-in. They do the tutorials there plus practice tasks (add a lead, call, hold a flat and more) that tick "
                   "themselves; WhatsApp, calls and email there never reach anyone. Points, levels, badges and a day streak make it a game, every step goes "
                   "on a timeline the owner can open per person, and finishing deletes the training workspace with a celebration."),
    ("5 Nov 2026", "Country and State on New project and Edit project details are now dropdowns you can search: every country, and the states of India, "
                   "the UAE, the USA, the UK, Canada and Australia, with the ones the company already uses at the top. A name that isn't listed can still be used."),
    ("29 Oct 2026", "Winning a deal now rains rupee notes and coins with a cash-register cha-ching and a card with the amount, target progress and any new badge, "
                    "once per deal. Teammates get a small pop-up. Home has a Your month card (target, streak, badges) and this month's leaders. "
                    "Owners set monthly targets and switches in Settings, Motivation & targets; each person can mute it for themselves."),
    ("29 Oct 2026", "Location: projects now have country, state, city, region, locality and sector (on New project, Edit project details and bulk upload). "
                    "Projects, Leads and a new Inventory page (every flat from every project) filter by those places and by project; a lead matches through its project "
                    "or a preferred area that names the place. The owner can add custom fields to projects; dropdown and yes/no ones become filters on Projects."),
    ("29 Oct 2026", "99acres time now shows a stopwatch that counts up from 00:00 to the minutes the owner set, with the Open 99acres button under it "
                    "and five numbered Steps to do on 99acres beside it (below it on phones). Refreshing the page keeps the time, since it runs from the check-in."),
    ("29 Oct 2026", "Language: every person can see the CRM in English, Hindi, Hinglish or Punjabi, picked from the menu under their name, Settings, "
                    "Appearance & language, or before signing in. The owner sets a starting language but can't lock it. The Help guide, tour and tutorials "
                    "change too; dates and amounts keep the Indian style, and messages to clients go out as written."),
    ("29 Oct 2026", "Light or dark is now every person's own choice, even when the owner has switched off employees' own changes. "
                    "The owner's light or dark setting is only where everyone starts."),
    ("29 Oct 2026", "Less motion now hides the light that sweeps across a tower, instead of leaving it as a still white streak."),
    ("28 Oct 2026", "99acres time: the owner can make sales reps spend 5, 10 or 15 minutes on 99acres after their first check-in of the day. "
                    "Until then the CRM shows only a countdown and an Open 99acres button, then opens by itself. Managers and the owner skip it; "
                    "the team board shows when each rep pressed Open 99acres. Off by default."),
    ("28 Oct 2026", "Rent agreements: keep each rented flat's agreement and end date; the person looking after it gets reminders (60, 30, 15 and 7 days before, "
                    "on the day and the day after) with a renewal task, their manager hears if it is still undecided, and renewing starts the next agreement."),
    ("28 Oct 2026", "Tour and training: a role-aware tour for new people, try-it walkthroughs on the real screens where nothing is saved, and tutorials the owner "
                    "picks from a library built from the Help guide. People the owner asks must finish them after first signing in; Settings, Training shows each person's progress."),
    ("28 Oct 2026", "Help page: a searchable how-to guide for every part of the CRM, marked by role, and a chat that answers questions from the guide "
                    "(written by AI when the company has a key, the best matching article otherwise). It never sees or changes CRM data."),
    ("28 Oct 2026", "Appearance: the owner picks one look for the whole team (liquid glass or simple, text size, sunlight mode, bold text, spacing, "
                    "light or dark, colour, less motion) and decides whether employees may change their own view."),
    ("28 Oct 2026", "Automatic lead assignment (now the default) and review mode, welcome WhatsApp and email for new leads, "
                    "first-call speed (60-second clock, alerts, report), bulk project upload from CSV or Excel, towers with a different number of flats per floor, "
                    "project details in a popup."),
    ("27 Oct 2026", "First version: the whole CRM in one overview plus a diagram for each part."),
]

UNVERIFIED = [
    "99acres pulling has not been tried with a real 99acres account yet; the 99acres feed format is unpublished, so the account manager may need to switch API access on.",
    "Several Integrations cards are demo-only (they never call the real service): Microsoft Teams, Zoom, Stripe and Razorpay on client records, Mailchimp, Meta Lead Ads and Google Analytics. They are not drawn as lead sources for that reason.",
    "Welcome messages on WhatsApp need an approved template on the company's number; they were read from the code, not sent to a real phone for this chart.",
    "The assistant's new actions (leave, check-in with the device's location, deals, clients, WhatsApp, email, calls, deleting) were tested on the server with a stand-in AI; a real AI key, a real phone's location and a call placed from the assistant were not tried yet.",
    "Showing received WhatsApp photos, videos, stickers and voice notes was tested against a stand-in for Meta's media download, not a real phone yet.",
    "WhatsApp campaigns were tested against a stand-in for Meta, not sent from a real number yet; template approval times and Meta's daily limits come from Meta.",
    "There is no buyer payment schedule (instalments, demand letters, receipts) in the CRM today. A deal holds one value and the flat's status; \"payments\" in the app means your own subscription billing.",
    "Exotel calling, WhatsApp Business and company email were read from the code, not re-tested against live accounts for this chart.",
    "Twilio calling (both ringing mobiles and talking in the CRM) was tested against a stand-in for Twilio, not a real Twilio account or phone yet.",
    "I did not trace which leads each role can see in lists (own vs team). Reports and reminder logs follow who reports to whom; the lead lists may differ.",
]


def page():
    S = []
    S.append('<title>CRM Wala Flow Map</title>\n<meta name="claude:viewport-fit-sides" content="cover">')
    S.append('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
             '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700&family=IBM+Plex+Mono:wght@500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap">')
    S.append(f"<style>{CSS}</style>")
    S.append('<div class="wrap">')
    S.append('''<header>
<span class="eyebrow">How the CRM works · end to end</span>
<h1>CRM Wala, from first enquiry to sold flat</h1>
<p class="lede">One page anyone can read to understand the whole CRM: where leads come from, what a rep does with them, how a buyer becomes a client and a deal, how flats change status, and what the owner can see. The big picture comes first, then each part up close.</p>
<div class="legend">
<span><i class="sw intake"></i>Enquiries and leads</span><span><i class="sw work"></i>What a rep does</span><span><i class="sw sale"></i>Sale and clients</span>
<span><i class="sw stock"></i>Projects and flats</span><span><i class="sw warn"></i>Waiting / on hold</span><span><i class="sw owner"></i>Owner and team</span>
<span><i class="sw ai"></i>AI</span><span><i class="sw pending"></i>Built, not live yet</span></div>
<nav class="toc" aria-label="Sections">
<a href="#overview">Big picture</a><a href="#roles">Who does what</a><a href="#setup">Getting set up</a><a href="#intake">Leads coming in</a>
<a href="#routing">Who gets the lead</a><a href="#visibility">Who sees which lead</a><a href="#welcome">Welcome messages</a><a href="#campaigns">WhatsApp campaigns</a>
<a href="#statuses">Lead statuses</a><a href="#lead-view">Opening a lead</a><a href="#next">Do this next</a><a href="#first-call">First-call speed</a><a href="#quiet-leads">Quiet leads</a><a href="#calling">Calling</a><a href="#whatsapp">WhatsApp</a><a href="#email">Email</a>
<a href="#followups">Follow-ups</a><a href="#visitfeedback">Visit feedback</a><a href="#inventory">Projects and flats</a><a href="#rentals">Rentals</a><a href="#sharing">Sharing with buyers</a><a href="#pipeline">Deals</a><a href="#motivation">Motivation</a>
<a href="#privacy">Phone privacy</a><a href="#attendance">Attendance</a><a href="#oversight">Owner's view</a><a href="#automations">Automations</a>
<a href="#ai">AI assistant</a><a href="#help">Help</a><a href="#training">Tour and training</a><a href="#clock">Background jobs</a><a href="#appearance">Appearance</a><a href="#language">Language</a><a href="#phone-app">Phone app</a><a href="#billing">Account and billing</a><a href="#menu">Menu map</a>
<a href="#coming">Coming next</a><a href="#unverified">Not verified</a><a href="#changes">Change log</a></nav>
</header>''')

    S.append('<section id="overview"><div class="sec-head"><span class="eyebrow">The big picture</span><h2>The whole CRM on one page</h2>'
             '<p>Read it left to right. The five numbered steps are the life of one buyer. The band on top is what the owner watches, '
             'the band at the bottom is your stock of flats, and the row under that runs across every step.</p></div>')
    S.append(fig(overview(), "An enquiry arrives (1), becomes a lead that is scored and assigned (2), a rep works it with calls, WhatsApp, email, visits and flats (3), "
                 "an interested buyer becomes a client and a deal in one click (4), and the deal moves through the pipeline until it is won or lost (5). "
                 "Holding a flat, winning and losing a deal change the flat's status on their own (green arrows).", "overview-fig"))
    S.append('</section>')

    S.append('<section id="roles"><div class="sec-head"><span class="eyebrow">People</span><h2>Who does what</h2>'
             '<p>Every person in a company has one role. These are the five built-in roles; the owner can also make custom roles '
             'with their own permissions in Settings, Team.</p></div>' + roles_table() + '</section>')

    S.append('<section><div class="sec-head"><span class="eyebrow">Up close</span><h2>Each part of the CRM</h2></div>')
    S.append(area("setup", "Getting a company set up",
                  "The owner signs up, the company's workspace is created with sensible defaults, and the owner invites the team and connects the channels they use. "
                  "The public website, sign-in and sign-up pages link to the Privacy Policy (/privacy), which anyone can read without logging in. "
                  "Someone already signed in who opens Sign in, Sign up or Forgot password goes straight to their dashboard instead.",
                  fig(D.setup(), "Six steps from sign-up to a working CRM. Each invited person gets a role and, optionally, a manager they report to.")))
    S.append(area("intake", "Leads coming in",
                  "Six ways in. Leads that arrive on their own (99acres, the website form, a new WhatsApp chat) go straight to a rep, unless the owner chose to review portal leads first. "
                  "Every new lead is scored, checked for duplicates, can get a welcome message and can start automations.",
                  fig(D.intake(), "Each row is one source: how it arrives, and the status it lands with. NoBroker is built but not live yet.")))
    S.append(area("routing", "Who gets the lead",
                  "The owner decides in Settings, Lead assignment. Automatic is the default, so a fresh enquiry reaches a rep within seconds.",
                  fig(D.routing(), "Left: the owner's choice. Right: how the automatic rep is picked, first rule that fits wins.")))
    S.append(area("visibility", "Who sees which lead",
                  "A rep sees only the leads assigned to them, plus every lead nobody has been given yet, so anyone can pick one up. The owner chooses, separately for managers and for sales reps, how much more they see.",
                  fig(D.visibility(), "Left: a lead and the owner's setting. Right: the three choices, and what each group gets by default.")))
    S.append(area("welcome", "Welcome messages",
                  "An optional hello on WhatsApp and email the moment a lead arrives, so the buyer hears from the company before a rep picks up the phone.",
                  fig(D.welcome(), "From a new lead to a logged welcome. One per channel, never twice.")))
    S.append(area("campaigns", "WhatsApp campaigns",
                  "The owner can send one approved WhatsApp message to many buyers at once: a launch, an offer, a price change. Replies land in each buyer's chat.",
                  fig(D.campaigns(), "Top: a campaign from template to report. Bottom: who is left out, what replies do, and when sending stops on its own.")))
    S.append(area("statuses", "Lead statuses",
                  "A lead's status says where the conversation stands. Most changes are made by the rep; sending the first email moves a lead to Contacted on its own.",
                  fig(D.statuses(), "The happy path runs left to right. Any open lead can be marked Not interested or Lost.")))
    S.append(area("lead-view", "Opening a lead",
                  "Click a lead anywhere in the CRM and it slides in from the right on top of the page you were on (a greyed-out strip of the list stays visible on the left, and the list keeps its search and filters). "
                  "One view holds everything a rep needs. A bar at the top shows where you are (Home / Leads / name), a Lead actions menu (log a call, follow up, visit, note, email, edit, convert, refresh, copy link, delete) and a blue Stage button. "
                  "Under it a tinted header shows the name, how warm the lead is (score and first tag), how fast the first call was, and one line with what they want, their area, source, when they last messaged on WhatsApp, the next follow-up and the owner. "
                  "On its right are the big Call lead button and the green Reply on WhatsApp button, which counts the buyer's messages still waiting for a reply, plus small buttons for voice log, WhatsApp helper, visit, follow-up, email and edit. "
                  "Below, the left side has tabs: Activities first (the green Do this next card and the latest activity as cards, with Full log for the whole timeline), then Matches, WhatsApp, Summary, Notes, Tasks, Emails, Calls, Site visits and Files. "
                  "The right side has Lead Profile & Requirements (Show more opens every field to edit in place) and Notes & Follow-ups (Speak to say a quick note, + for a follow-up), then Visits, which starts closed; each person's browser remembers what they keep open. "
                  "On a phone it all stacks in that order. "
                  "Edit opens a side drawer with three tabs: Basic details, Contact info and Requirements. Close with the X, Esc or the Back button. "
                  "A pasted link or a refresh shows the same lead as a full page, so shared links still work. The slide-in and the edit drawer are the same in every look.",
                  ""))
    S.append(area("next", "Do this next",
                  "Every open lead gets one clear next step, shown on the lead page, the leads list and the home screen. It is worked out by fixed rules, not AI, so it is instant and the same for everyone. "
                  "The rules are checked in this order and the first one that fits wins. A small icon shows the kind of step (phone for a call, chat bubble for WhatsApp, calendar for a visit, clock for a follow-up, tick list for a to-do); there are no red dots, and a quiet word (Now, Overdue, Today) says how soon.",
                  ladder()))
    S.append(area("first-call", "First-call speed",
                  "Fresh leads go cold fast, so the CRM times the first call. On by default with a 60-second limit; the owner can change it.",
                  fig(D.first_call(), "Top: the clock and what stops it. Bottom: what happens when it runs out.")))
    S.append(area("quiet-leads", "Quiet leads",
                  "Leads that stop responding clutter every list. Once a week, on the day the owner picks in Settings, Quiet leads, each rep is shown their own leads that have gone quiet (7 to 30 days, 15 by default) and can mark the dead ones in one go.",
                  fig(D.quiet_leads(), "Top: the weekly check. Below: closing the pop-up without marking anything.")))
    S.append(area("calling", "Calling through the company number",
                  "Once Exotel or Twilio is connected (the owner picks one in Integrations), the Call button never shows anyone's number to the other side, so the client stays with the company if a rep leaves. With Twilio the owner can also let reps talk right in the CRM with a headset or the computer's microphone.",
                  fig(D.calling(), "Three phones, read top to bottom. Outgoing calls ring the rep first, then the client. Callbacks ring whoever handles that lead.")))
    S.append(area("whatsapp", "WhatsApp",
                  "Each company connects its own WhatsApp Business number. Meta's rule decides what can be sent: anything within 24 hours of the client's last message, otherwise only an approved template (any approved template can be picked in the chat; one with a photo or PDF at the top asks for the file, and offers never go to someone who said stop). "
                  "Photos, videos, stickers, voice notes and documents a client sends are fetched from Meta and shown in the chat.",
                  fig(D.whatsapp(), "Top: sending. Bottom: what happens to a reply. A message from an unknown number becomes a new lead.")))
    S.append(area("email", "Email",
                  "The owner connects the company's email account once in Settings, Email. Everyone's CRM email then goes through it, under their own name.",
                  fig(D.email(), "Writing, sending, tracking and logging an email. Failures are shown as failures.")))
    S.append(area("followups", "Follow-ups and reminders",
                  "Anything with a time gets a reminder pop-up for the person it belongs to, a few minutes before. The owner can see who saw and who ignored each one.",
                  fig(D.followups(), "From scheduling something to the owner's reminder log.")))
    S.append(area("visitfeedback", "Feedback after a site visit",
                  "When a sales rep marks a site visit done, the CRM opens a short feedback survey for that visit, already tied to the client, project, flat and rep. "
                  "The rep fills it in on the phone: how happy the client was (stars), the property and location, likes and dislikes, buy or rent, concerns, the next step the client wants "
                  "and the team's suggested questions, with the client's finger signature or a photo as confirmation. Picking a next follow-up date books a follow-up task. "
                  "Until the survey is in, the rep gets a gentle reminder. The Visit feedback page (Sales menu) lists Feedback Pending, Follow-up Required and Completed with the reminders sent, "
                  "and the same label shows on the deal's card in the Pipeline.",
                  fig(D.visit_feedback(), "From a finished site visit to a clear next step.")))
    S.append(area("inventory", "Projects, towers and flats",
                  "Each project (society) holds where it is (country, state, city, region, locality, sector), its brochure, photos, RERA number, amenities, sizes, "
                  "floor plans and any fields the owner added in Settings, Custom fields (under Workspace; the owner can also reach it from a flat's Edit details, with Add a field). Flats are drawn as a building, coloured by status, and the Inventory page "
                  "lists every flat from every project. Projects, flats and leads can all be filtered by place or project.",
                  fig(D.inventory(), "Top: how stock is organised. Bottom: the life of one flat. Green arrows are changes the CRM makes on its own.")))
    S.append(area("rentals", "Rent agreements and renewals",
                  "For rented flats, the CRM keeps the rent agreement and its end date, and makes sure somebody acts before it runs out: the person looking after it is reminded "
                  "ahead of time with a renewal task, and their manager is told if it is still undecided close to the end.",
                  fig(D.rentals(), "From adding an agreement to renewing it or letting it go. Green arrows are changes the CRM makes on its own.")))
    S.append(area("sharing", "Suggesting and sharing flats with buyers",
                  "From a lead, the CRM suggests flats and societies that fit. The rep can send a side-by-side PDF or a link to a no-login society page.",
                  fig(D.sharing(), "From a lead's needs to something the buyer can open on their phone.")))
    S.append(area("pipeline", "Deals and the pipeline",
                  "A deal is the sale itself, usually on one flat. The owner can rename stages and change the percentages in Settings, Pipelines.",
                  fig(D.pipeline(), "Default stages and what winning or losing does.")))
    S.append(area("motivation", "Celebrations, targets and the leaderboard",
                  "Winning a deal is celebrated with falling notes and coins and a cash-register sound, once per deal. Less motion keeps the card and sound but not the falling money. "
                  "Each person can turn the sound, the money or teammates' pop-ups off for themselves; the owner can turn them off for everyone and sets monthly targets.",
                  fig(D.motivation(), "Top: what happens when a deal is won. Bottom: where people see their progress and where it is set.")))
    S.append(area("privacy", "Phone privacy",
                  "On by default. Numbers are masked by the server itself, so they can't be read from the screen, an export or the browser.",
                  fig(D.privacy(), "Who sees what. Reps still call and message clients through the CRM.")))
    S.append(area("attendance", "Attendance and location",
                  "Everyone checks in and out from the CRM, on their phone at a site or at the office. Location is only taken while the CRM is open and the person has allowed it.",
                  fig(D.attendance(), "Top: the day. Middle: leave. Then location pings for the owner. Bottom: 99acres time before a rep's CRM opens.")))
    S.append(area("oversight", "What the owner sees",
                  "The home dashboard switches between the whole team and just me. Reports cover revenue, sales, leads, conversion, pipeline, team performance, deal speed, activity, forecast, "
                  "where customers came from, inventory, site visits and projects. Any report can be exported as CSV or PDF or emailed daily, weekly or monthly. "
                  "The audit log records who changed what, including every phone number revealed.",
                  ""))
    S.append(area("automations", "Automations",
                  "The owner or a manager builds simple rules: when something happens, do these steps. This is how auto-assigning leads works.",
                  fig(D.automations(), "Triggers on the left, steps on the right. Violet steps use AI when a key is connected.")))
    S.append(area("ai", "AI assistant",
                  "Ask in plain words, by talking or typing. The assistant opens in Voice: a sphere of dots appears in the middle of the screen over a blurred page and listens straight away, in English, Hindi or Punjabi. "
                  "It answers aloud and shows the result right there: a table for a list, the details for one lead, client or deal, figures and a chart for numbers. Nobody has to open the CRM pages. "
                  "It can do what the person could do on the screens, within their role: leads, clients and deals (stage, value, won or lost), tasks, notes, calls, site visits, flats, "
                  "their own check-in, check-out and leave (apply or cancel), approving or turning down their team's leave, fixing a teammate's day, WhatsApp messages, emails, calls through the company number, "
                  "rent agreements (add, renew, not renewing, edit), projects, towers, floors and flats (add or edit), sending a client the society page, a comparison PDF or an approved WhatsApp template, and deleting a record. Owners and admins can also change settings by asking: office hours, weekly off, leave a year and holidays, reminder pop-ups, lead assignment, welcome messages, tags, lead statuses and the team; the owner can run WhatsApp campaigns the same way. Anyone can change their own settings by asking, and owners and admins any company setting, pipelines, automations, custom fields, teams, roles, pasted imports and duplicate merges. "
                  "Asked to add a lead, client, deal, task, note, call or site visit, apply for leave, check in or out, or make a small edit, it saves it at once and shows what it saved, with Undo where possible. "
                  "It asks first only when something is missing or the change is important (holding, booking or repricing a flat, converting a lead, a deal won or lost, moving or cancelling a visit or leave, calling a client, a possible duplicate). "
                  "Sending a WhatsApp or email, deleting, approving leave and many leads at once always need a tap on Approve. "
                  "What it can't do itself (typing a password or key, paying, picking a file from the device) it says plainly and opens the right page. "
                  "Everything the AI creates or changes carries an AI mark on leads, tasks and notes, and the audit log says so too, because the AI can make mistakes. "
                  "Text, a small chat where every change is a card you approve, is one tap away, and each person picks their own default in Settings, AI assistant. "
                  "The assistant reads only what that person is allowed to see, with phone numbers hidden where they are hidden for them. Listening and reading aloud happen in the browser (Chrome, Edge, Safari), so voice adds no extra cost. "
                  "Without an AI key it runs in basic mode on simple rules.",
                  fig(D.ai(), "Where the AI comes from, and what happens to a question.")))
    S.append(area("help", "Help: guide and questions",
                  "Help, at the bottom of the menu (More on a phone), opens a step-by-step guide to the whole CRM, organised by area and marked by who can do each thing. "
                  "Anyone can search it or ask a question in their own words. With the company's AI key the answer is written by AI from the guide; without one, "
                  "or for people whose role doesn't use AI, the best matching article is shown. Either way it only explains how to use the CRM.",
                  fig(D.help_page(), "From a question to an answer that comes only from the guide.")))
    S.append(area("training", "Tour and training",
                  "Someone new gets a one-minute tour of the basics the first time they sign in (different for reps and for owners and managers), and can replay it from Help. "
                  "Try-it walkthroughs dim the screen and let them press only the highlighted button; any save is caught, so nothing changes. "
                  "The owner picks tutorials from a library built from the Help guide (Find your way, Leads, Calls and Follow-ups to start with), practice tasks, and the roles that must finish them. "
                  "With the training workspace on (the default), each of those people trains in their own practice copy of the CRM with made-up data: the real company data "
                  "isn't in it and nothing there reaches a buyer. Practice tasks tick themselves when really done there. Points, levels, badges and a streak make it a game; "
                  "every step goes on a timeline. Finishing deletes the training workspace. Settings, Training shows every person's progress, points and timeline.",
                  fig(D.training(), "From a first sign-in to finished training, and what the owner sees.")))
    S.append(area("clock", "Jobs that run on their own",
                  "These run on a timer in the background, so reminders, holds and portal leads keep moving even when nobody is signed in.",
                  fig(D.clock(), "Background jobs by how often they run.")))
    S.append(area("columns", "Choosing table columns",
                  "Every table in the CRM (leads, clients, builders, deals, flats in a project, reports, attendance register, team, training, billing, and the platform admin tables) "
                  "has a Columns button. It opens a small panel with a search box, a tick for each column, a reset arrow back to the usual columns, a select-all button and Done. "
                  "The name column always stays. The choice is remembered for each table on that device for that login only; it is never sent to the server and changes no records, "
                  "so one person's view never affects anyone else's. A column added later shows by its own default. On phones the leads and clients lists are cards, so they have no Columns button; "
                  "other tables scroll sideways and use the same panel.",
                  ""))
    S.append(area("appearance", "How the CRM looks",
                  "The owner sets one look in Settings, Appearance & language, and every employee's phone and computer follows it: liquid glass or a simple solid style, "
                  "normal, large or extra large text, sunlight mode (darker text, solid cards), bold text, compact or roomy spacing, light or dark, the colour and less motion (which also hides the light that sweeps across a tower). Moving pictures pause by themselves while the person is in another tab or app. "
                  "One button sets everything up for site visits in bright sun. The owner also decides whether employees may change their own view; "
                  "when that is off, everyone sees exactly what the owner chose, and a person's earlier changes come back if it is turned on again. "
                  "Light or dark is the one exception: every person always picks it for themselves (in Settings, Appearance & language or the menu under their name), "
                  "and the owner's choice is only where everyone starts.",
                  ""))
    S.append(area("language", "Language",
                  "Every person picks the language their screens are in: English, Hindi, Hinglish or Punjabi. It is always their own choice; "
                  "the owner only sets the starting language for people who haven't picked one.",
                  fig(D.language(), "How the CRM decides which language to show.")))
    S.append(area("phone-app", "Install it on a phone",
                  "The CRM can be installed on a phone or computer like an app, without an app store. Settings, Install the app (More, then Install app on a phone, "
                  "or Help, then Install the app) shows a one-tap Install button where the browser allows it and simple steps for iPhone, Android and computers.",
                  fig(D.phone_app(), "From the browser to the home screen, and how updates reach the phone.")))
    S.append(area("billing", "Account and billing",
                  "Each company starts on a free trial with everything on. Customer data is never deleted, even when an account is restricted for non-payment.",
                  fig(D.billing(), "The account's states. Only the Owner can manage billing.")
                  + '<p style="color:var(--muted);font-size:14px">Behind the scenes there is a separate platform console for the CRM Wala team: companies, users, plans, coupons, feature switches, '
                    'system emails, sign-up analytics, health, and logging in as a customer to help them (with a time-limited grant).</p>'))
    S.append('</section>')

    S.append('<section id="menu"><div class="sec-head"><span class="eyebrow">Finding things</span><h2>Menu map</h2>'
             '<p>Where each part lives in the app\'s left menu. Home is on top and Settings at the bottom; everything else sits in five folding sections (Work, Sales, Properties, Insights, Tools), shown on each card. Only one section is open at a time, and the one holding the page you are on opens by itself.</p></div>' + cards(MENU) + '</section>')
    S.append('<section id="coming"><div class="sec-head"><span class="eyebrow">Built, waiting to go live</span><h2>Coming next</h2>'
             '<p>These are built and waiting in review, but they are not part of the app yet, so the diagrams above leave them out except NoBroker.</p></div>'
             + cards(PENDING, pending=True) + '</section>')
    S.append('<section id="unverified"><div class="sec-head"><span class="eyebrow">Read with care</span><h2>What this chart could not confirm</h2></div>'
             '<ul class="plain">' + "".join(f"<li>{escape(u)}</li>" for u in UNVERIFIED) + '</ul></section>')
    S.append('<section id="changes"><div class="sec-head"><span class="eyebrow">Kept up to date</span><h2>Change log</h2>'
             '<p>This map is updated whenever a feature is added to the CRM.</p></div>'
             '<ul class="plain">' + "".join(f"<li><b>{escape(d)}</b>: {escape(t)}</li>" for d, t in CHANGES) + '</ul></section>')
    S.append(f'<footer>Drawn from the CRM Wala code and project notes. Last updated {UPDATED}.</footer>')
    S.append('</div>')
    return "\n".join(S)


HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="How CRM Wala works end to end: enquiry to sold flat, with a diagram for each part.">
<style>html{color-scheme:light dark}body{margin:0}img{max-width:100%}</style>
"""

html = page()
if not FRAGMENT:
    html = HEAD + html.replace('<div class="wrap">', '</head>\n<body>\n<div class="wrap">', 1) + "\n</body>\n</html>\n"
with open(OUT, "w") as fh:
    fh.write(html)
print("wrote", OUT, len(html))
