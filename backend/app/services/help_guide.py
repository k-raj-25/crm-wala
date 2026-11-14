"""The user guide behind the Help page, and the only thing the Help chat may answer from.

Written from the real screens and docs/flow-map. When a feature changes, change its article here too, in the same PR.
Each article: id, area, title, summary (one line), steps, optional tips, the page it lives on (url), who it is for
(`roles`, None = everyone) and the permission needed to do it (`perm`), so the page can tell people what their role can do.
"""
from __future__ import annotations

import functools
import math
import re

from app.i18n import tr

AREAS: list[dict] = [
    {"key": "start", "title": "Getting started", "icon": "rocket", "blurb": "Find your way around and set up the basics."},
    {"key": "leads", "title": "Leads", "icon": "users", "blurb": "Enquiries: adding, assigning, working and closing them."},
    {"key": "calls", "title": "Calls", "icon": "phone", "blurb": "Calling through the company number, first-call speed, hand-overs."},
    {"key": "messages", "title": "WhatsApp and email", "icon": "message", "blurb": "Messaging buyers and what happens to their replies."},
    {"key": "projects", "title": "Projects and flats", "icon": "building", "blurb": "Societies, towers, flats, holds, prices and rent agreements."},
    {"key": "sharing", "title": "Sharing with buyers", "icon": "share", "blurb": "Suggesting flats, comparisons and the society page."},
    {"key": "deals", "title": "Clients and deals", "icon": "kanban", "blurb": "Turning a lead into a client and a deal, and closing it."},
    {"key": "plan", "title": "Calendar and follow-ups", "icon": "calendar", "blurb": "Site visits, to-dos, Daily Plan and reminder pop-ups."},
    {"key": "attendance", "title": "Attendance", "icon": "clock", "blurb": "Check in and out, leave, the register and locations."},
    {"key": "owner", "title": "Reports and the owner's view", "icon": "chart", "blurb": "Dashboards, reports, the audit log and automations."},
    {"key": "ai", "title": "AI assistant", "icon": "sparkles", "blurb": "Asking in plain words and approving what it prepares."},
    {"key": "settings", "title": "Settings and team", "icon": "settings", "blurb": "People, roles, appearance, integrations and data."},
    {"key": "account", "title": "Account and billing", "icon": "card", "blurb": "Your plan, trial, payments and security."},
]

OWNER = ["owner"]
ADMINS = ["owner", "admin"]
MANAGERS = ["owner", "admin", "manager"]


def _a(id, area, title, summary, steps, url, *, keywords="", tips=(), roles=None, perm=None) -> dict:
    return {"id": id, "area": area, "title": title, "summary": summary, "steps": list(steps), "tips": list(tips), "url": url,
            "keywords": keywords, "roles": roles, "perm": perm}


ARTICLES: list[dict] = [
    # ---- Getting started --------------------------------------------------------------------------------------------------
    _a("find-your-way", "start", "Find your way around",
       "The left menu holds everything; the most used pages sit on top and the rest fold under More.",
       ["Home shows the dashboard, Do this next and how fast first calls are happening.",
        "Projects, Inventory, Leads, Clients, Pipeline, Calendar, Daily Plan, Attendance and Inbox are always in the menu.",
        "Campaigns (owner only), Rentals, Reports, Builders, Activities, Automations, AI Assistant and Integrations sit under More.",
        "On a phone, the bar at the bottom has Home, Projects, Leads and Daily Plan; tap More for the rest, Settings and Help."],
       "/app", keywords="menu sidebar navigation where find page more mobile phone bottom bar",
       tips=["The search box at the top (Ctrl K or ⌘K) finds any lead, client, project or page, and runs commands like Add lead."]),
    _a("shortcuts", "start", "Keyboard shortcuts",
       "Shortcuts make the CRM faster on a computer.",
       ["Press ? on any page to see every shortcut.",
        "Ctrl K (⌘K on a Mac) opens search and commands. C opens the quick create menu.",
        "Press G and then a letter to jump: G L for Leads, G B for Projects, G V for Inventory, G P for Pipeline, G T for Daily Plan, G K for Calendar.",
        "Press [ to collapse or expand the left menu, and Esc to close any dialog."],
       "/app", keywords="shortcut keyboard hotkey keys command palette search ctrl cmd"),
    _a("install-app", "start", "Install the CRM on your phone",
       "Put CRM Wala on your home screen so it opens full screen like any other app. No app store needed.",
       ["Open Settings, Install the app (on a phone: More, then Install app). Or press Help, then Install the app.",
        "On Android in Chrome, press Install CRM Wala if you see it. Otherwise tap the browser menu (⋮), then Install app or Add to Home screen.",
        "On iPhone or iPad, open the CRM in Safari, tap the Share button, then Add to Home Screen, then Add.",
        "On a computer, Chrome and Edge show an install icon at the right end of the address bar.",
        "The app updates itself. When a new version is ready, a message at the bottom says so: press Refresh now. Settings, Install the app also has Check for updates. If it says Couldn't check right now, the CRM's server couldn't be reached: check the internet and try again.",
        "It needs the internet. With none, it shows a You're offline page and a bar at the top of the screen, and carries on when the internet is back."],
       "/app/settings/install", keywords="install app phone mobile home screen add to home screen pwa android iphone ios download apk offline icon shortcut update refresh version",
       tips=["Leads, client numbers and photos are never kept on the phone, and signing out clears what the phone was holding, so a shared phone is safe."]),
    _a("owner-setup", "start", "Set up your company",
       "The order that gets a new company working in a day.",
       ["Sign up, verify your email and answer the short onboarding questions. Lead statuses, a pipeline and the roles are created for you.",
        "Add your projects: Projects, New project, or upload many at once from a spreadsheet.",
        "Invite your team in Settings, Team, with a role and who each person reports to.",
        "Connect your channels: WhatsApp, company calling (Exotel), company email, 99acres and, if you like, an AI key.",
        "Decide who gets new leads in Settings, Lead assignment, and look at First-call speed, Welcome messages and Appearance.",
        "Pick the tutorials new reps must finish in Settings, Training."],
       "/app/settings/team", keywords="setup onboarding start new company first day configure begin", roles=OWNER),
    _a("roles-overview", "start", "What each role can do",
       "Every person has one role. Owner, Admin, Manager, Sales rep and Viewer are built in.",
       ["Owner: everything, including billing, appearance for everyone and deleting the company.",
        "Admin: everything except billing; sees full phone numbers.",
        "Manager: works and edits the team's records, imports, reports, automations and integrations; reveals phone numbers one at a time.",
        "Sales rep: works leads, clients, deals, tasks and visits, can call clients and use the AI assistant; can't delete records and sees phone numbers masked.",
        "Viewer: can look but not change anything."],
       "/app/settings/roles", keywords="role permission access admin manager sales rep viewer owner who can what allowed",
       tips=["The owner can make custom roles with their own permissions in Settings, Roles & permissions."]),
    _a("take-the-tour", "start", "Take the tour",
       "A one-minute tour that points at the few things you need on day one.",
       ["New people get the tour by themselves the first time they sign in. Press Skip tour any time.",
        "To see it again, open Help and press Take the tour (or Help, Take the tour in the left menu).",
        "The tour is different for sales reps and for owners and managers, so each sees only their basics.",
        "Help, Try it shows short walkthroughs where you press the real buttons yourself. Nothing is saved while one runs."],
       "/app/help", keywords="tour guided tour walkthrough intro introduction new user first time show me around replay try it practice"),
    _a("training-tutorials", "start", "Finish your training",
       "Short tutorials on the basics, and practice tasks you do in your own training workspace.",
       ["If the owner gave you training, it opens when you first sign in. Each tutorial takes about two minutes.",
        "Open a tutorial, read the steps, press Try it to do it on the screens, then answer the questions.",
        "A wrong answer shows why; change it and check again. The tutorial is done when every answer is right.",
        "If the owner turned on the training workspace, you train there on made-up data and also do the practice tasks.",
        "Until you finish, the CRM shows your training first (or a reminder on every page, if the owner chose that).",
        "Open Training from Help any time to take the other tutorials too."],
       "/app/training", keywords="training tutorial course learn lesson quiz questions finish complete onboarding new rep must do"),
    _a("training-workspace", "start", "Your training workspace",
       "Your own practice copy of the CRM with made-up leads, projects and tasks. It's deleted when you finish.",
       ["When you first sign in with training to do, the CRM opens your training workspace by itself. A yellow bar at the top says you're in it.",
        "Everything works as at work, on practice data only: the company's real leads and clients aren't in it.",
        "WhatsApp messages, calls and emails there are practice. Nobody receives them and no phone rings.",
        "Do the practice tasks on the Training page, like Add a new lead or Hold a flat. Press Go to start one; each is ticked by itself once you do it.",
        "Leave any time and come back where you left off: your training workspace stays until you finish.",
        "When every tutorial and practice task is done, press Finish training. The training workspace and its practice data are deleted, and you go to the real CRM."],
       "/app/training", keywords="training workspace practice sandbox mock dummy demo data test fake trial copy safe delete finish yellow bar"),
    _a("training-points", "start", "Points, badges and your training timeline",
       "Training earns points and badges, and every step you take is kept on a timeline.",
       ["Passing a tutorial's questions earns 50 points on the first try, 30 on the second and 20 after that.",
        "Each practice task earns its points (shown beside it), every badge 10 more, and finishing 100.",
        "Points move you up the levels: Rookie, Learner, Go-getter, Pro and Star.",
        "Badges are for things like doing every practice task, or getting every tutorial right first time. Locked ones say how to earn them.",
        "The streak counts days in a row with some training.",
        "Open Your timeline on the Training page to see every step with its time and points. The owner sees the same timeline for each person."],
       "/app/training", keywords="points score badges level streak gamified game leaderboard rewards timeline history steps progress"),

    # ---- Leads ------------------------------------------------------------------------------------------------------------
    _a("add-lead", "leads", "Add a lead",
       "Type an enquiry in, or let the CRM fill it from a message, photo or voice note.",
       ["Press C (or the + button at the top) and choose Lead.",
        "Fill the name, phone, what they want (buy or rent), size, budget and preferred areas. A lead can have several areas.",
        "Pick who handles it. Save.",
        "Or, on Leads, press Capture with AI: paste a WhatsApp message, add a visiting card photo or speak, check the filled lead and approve it."],
       "/app/leads", keywords="lead enquiry add create new buyer customer walk in manual capture paste photo voice", perm="leads.create",
       tips=["Phone boxes only take numbers; letters and symbols are removed as you type or paste.",
             "If the phone or email already exists, the CRM warns you about the duplicate."]),
    _a("lead-sources", "leads", "Where leads come from",
       "Leads arrive by hand, from 99acres, the website form, a new WhatsApp chat and spreadsheet imports.",
       ["99acres: the owner's 99acres login is checked every 15 minutes, and 99acres can also push enquiries.",
        "Website form: your form link, or Zapier posting to it.",
        "WhatsApp: a message from a number the CRM doesn't know becomes a new lead.",
        "By hand, or with Capture with AI.",
        "Import: upload a CSV or Excel file in Settings, Import & export."],
       "/app/integrations", keywords="source portal 99acres website form whatsapp import where leads come from intake channel"),
    _a("lead-assignment", "leads", "Who gets a new lead",
       "Leads that arrive on their own go straight to a rep, unless the owner chose to review portal leads first.",
       ["The owner chooses in Settings, Lead assignment: automatic (the default) or review portal leads first.",
        "Automatic picks, in order: the rep who already handles this buyer, then the rep for the project they asked about, then whoever has the fewest open leads.",
        "Only the people ticked in the rotation get leads; people on approved leave today are skipped.",
        "Leads you add by hand go to the person you pick. Imports keep the owner from the file."],
       "/app/settings/lead-assignment", keywords="assign auto assign round robin rotation distribute who gets lead routing owner", roles=ADMINS, perm="settings.manage",
       tips=["An automation that assigns on Lead created runs first and wins."]),
    _a("lead-visibility", "leads", "Who can see which lead",
       "A rep sees only the leads assigned to them, plus every lead nobody has been given yet. The owner decides how much more managers and reps see.",
       ["The owner chooses in Settings, Lead visibility, separately for managers and for sales reps: own and unassigned leads, their team and unassigned leads, or every lead.",
        "By default a sales rep sees their own leads and the unassigned ones, and a manager sees their team's leads and the unassigned ones. The owner and admins always see every lead.",
        "A team is the people who report to someone (set in Settings, Team) or who share a team. A manager nobody reports to sees the people ranked below them.",
        "It holds everywhere: the Leads list, search, filters and export, the lead page and direct links, reports, the home screen, calls, WhatsApp and the AI assistant. A lead you can't see opens as not found.",
        "To pick up an unassigned lead, open it and make yourself the owner. Reassigning a lead moves it at once: the new person sees it, the old one no longer does."],
       "/app/settings/lead-visibility", keywords="visibility hide show leads other reps own leads team unassigned privacy who can see lead restrict",
       tips=["If a rep says a lead has vanished, check who it is assigned to. Contacts, companies and deals are not affected."]),
    _a("awaiting-review", "leads", "Accept or reject leads awaiting review",
       "In review mode, portal enquiries wait until someone picks who handles them.",
       ["Open Leads and filter Status to Awaiting review (99acres also has a Leads awaiting review button).",
        "Open a lead, check it isn't spam or a broker, and accept it by giving it an owner, or reject it."],
       "/app/leads?status=pending_review", keywords="awaiting review pending accept reject portal spam broker approve", perm="leads.update"),
    _a("lead-statuses", "leads", "Lead statuses",
       "A status says where the conversation stands.",
       ["New enquiry: most leads start here.",
        "Contacted: set by hand, or on its own when the first email goes out.",
        "Interested: they know what they want.",
        "Became a client: you converted them; a client and a deal were made.",
        "Not interested and Lost: kept for reports. Any open lead can be marked either."],
       "/app/leads", keywords="status stage new contacted interested lost not interested change move",
       tips=["Owners can rename statuses and add their own in Settings, Lead statuses."]),
    _a("table-columns", "start", "Choose which columns a table shows",
       "Every table has a Columns button, so you see only what you need.",
       ["Press Columns above a table (on Leads, Clients, Builders, Deals, reports, attendance, team and more).",
        "Tick a column to show it, untick to hide it. The first column (the name) always stays.",
        "Type in Search columns to find one in a long list. The reset arrow goes back to the usual columns; the tick-list icon shows all of them. Press Done to close.",
        "The CRM remembers your choice for each table, on this device, for your login only. It changes nothing for anyone else and no records are touched."],
       "/app/leads", keywords="columns column show hide table choose pick customise customize view reset select all search list fields"),
    _a("do-this-next", "leads", "Do this next",
       "Every open lead shows one clear next step, on the lead page, the leads list and Home.",
       ["It is worked out by fixed rules, not AI, so it is instant and the same for everyone.",
        "Urgent steps come first: accept a review lead, reply on WhatsApp, call back a missed call, call a new enquiry.",
        "Then visits and holds: confirm today's visit, note how a visit went, get a decision before a hold ends.",
        "Then follow-ups and to-dos, and finally re-engaging leads nobody has spoken to for 7 days.",
        "A small icon shows the kind of step: a phone for a call, a chat bubble for WhatsApp, a calendar for a visit, a clock for a follow-up and a tick list for a to-do. There are no red dots; the word beside it (Now, Overdue, Today) says how soon.",
        "On Home, the card follows the Team or Me switch on the dashboard."],
       "/app", keywords="do this next next step action what should i do priority suggestion"),
    _a("work-a-lead", "leads", "Work a lead",
       "Click a lead and it slides in over the list. Everything about one buyer is in that one view, with no new page.",
       ["Click a lead in any list. It opens from the right on top of the page you were on, with a greyed-out strip of the list still showing on the left, so your search and filters are still there when you close it (X, Esc or the Back button).",
        "The bar at the top shows where you are (Home / Leads / name). On its right, Lead actions holds Log a call, Follow up, Create visit, Add note, Email, Edit all fields, Convert to client, Refresh, Open as a full page, Copy link and Delete. The blue Stage button changes the lead's stage.",
        "The tinted header shows the name, how warm the lead is (with its score and first tag), how fast the first call was, and one line with what they want (size, buy or rent, budget), their preferred area, source, when they last messaged on WhatsApp, the next follow-up and the owner.",
        "On the right of the header: the big Call lead button (Log a call when company calling is not set up), the green Reply on WhatsApp button with a count of their messages still waiting for a reply, and small buttons for Log by voice, WhatsApp helper, Create visit, Follow up, Email and Edit.",
        "Below on the left are the tabs. Activities comes first: the green Do this next card says the one thing to do now with a button that does it, and Latest activities shows the newest steps as cards. Press Full log for the whole timeline. The other tabs are Matches (flats and societies that fit), WhatsApp, Summary, Notes, Tasks, Emails, Calls, Site visits and Files.",
        "On the right: Lead Profile & Requirements shows looking to, budget, preferred area, mobile and more. Press Show more to see every field and click any value to change it, or press Edit. Show less folds it back. Long lists of areas or tags show the first three and a +more count.",
        "Notes & Follow-ups shows the next follow-up, the next three to-dos and the latest notes. Press Speak to say a quick note in Hindi or English, then Save note; the + button adds a follow-up. Visits starts closed with one line saying what is inside. The CRM remembers on your device what you keep open.",
        "Edit opens a side drawer with three tabs: Basic details, Contact info and Requirements. Press Save changes when you are done.",
        "Set a follow-up with Follow up so it shows in Daily Plan and Do this next.",
        "Lead actions, Open as a full page opens the lead on its own page. A pasted link or a refresh also shows the full page. On a phone everything stacks: header, tabs, then the profile and notes."],
       "/app/leads", keywords="lead page panel slide open work note log call timeline follow up visit details edit drawer budget actions stage lead actions reply whatsapp speak profile requirements matches cards full log", perm="leads.update"),
    _a("find-leads", "leads", "Find and filter leads",
       "Filter, sort and pick columns on the leads list, or search in plain words.",
       ["Press Filters to open one wide panel with every filter side by side (status, owner, size, budget, source, tags, follow-up and more); on a phone they stack in one list you scroll. Columns lets you choose what shows.",
        "Filters, Location and project: pick a country, state, city, region, locality, sector or project. A lead shows when its project is there, or when one of its preferred areas names that place.",
        "Tick several leads to change status, owner or tags in one go.",
        "Press Ask AI next to search and type, for example: 3BHK buyers in Baner under 1.5 Cr not contacted in 10 days."],
       "/app/leads", keywords="search filter find list column sort bulk select ask ai plain words view location city state country sector region locality project"),
    _a("import-leads", "leads", "Import leads from Excel or CSV",
       "Bring an old list in with a check before anything is saved.",
       ["Open Settings, Import & export.",
        "Upload the file and match its columns (or press Map with AI).",
        "Check the preview: bad rows are shown before saving. Then import.",
        "Duplicates are found by phone and email, and Possible duplicates lets you merge them later."],
       "/app/settings/data", keywords="import excel csv xlsx spreadsheet upload bulk old data", perm="data.import"),
    _a("delete-record", "leads", "Delete a lead, client or deal",
       "Remove a record you added by mistake.",
       ["Open the record. On a lead press Lead actions; on a client or deal press More actions (the ⋯ button).",
        "Choose Delete and confirm. The deletion is recorded in the audit log.",
        "Sales reps and viewers can't delete; ask a manager, admin or the owner.",
        "To merge two copies of the same person instead, use Possible duplicates in Settings, Import & export."],
       "/app/leads", keywords="delete remove lead client deal record mistake trash merge duplicate", roles=MANAGERS, perm="leads.delete"),
    _a("phone-privacy", "leads", "Why client phone numbers are hidden",
       "To stop a client list walking out with a rep, numbers can be masked for most roles.",
       ["Owners and admins see full numbers. Managers see them masked and can Reveal one at a time.",
        "Sales reps and viewers see only the last digits.",
        "Everyone can still Call and WhatsApp from the CRM: the client sees the company number.",
        "Every reveal is written to the audit log, and only the owner can switch Hide phone numbers from employees off, in Settings, Workspace & branding."],
       "/app/settings/workspace", keywords="phone number hidden masked privacy reveal see number dots stars why can't see"),

    # ---- Calls ------------------------------------------------------------------------------------------------------------
    _a("call-client", "calls", "Call a client from the company number",
       "Neither side sees the other's personal number, so the client stays with the company.",
       ["Press Call on a lead or client.",
        "Your phone rings first from the company number; pick up and the client is rung.",
        "The call is logged on the timeline, with the recording if the owner switched recording on.",
        "Without company calling connected, use Log a call to record a call made from your own phone."],
       "/app/leads", keywords="call phone dial ring exotel company number outgoing", perm="calls.place"),
    _a("callbacks", "calls", "When a client calls back",
       "Calls to the company number ring whoever handles that lead.",
       ["The CRM recognises the number and rings the lead's rep.",
        "If they don't pick up, it rings the fallback person the owner chose.",
        "A number the CRM doesn't know can become a new lead, if the owner switched that on."],
       "/app/integrations", keywords="callback incoming call missed call client calls back ring fallback"),
    _a("hand-over-call", "calls", "Hand a live call to your manager",
       "Pass a buyer to someone senior without hanging up.",
       ["During a live call, press Hand over on the call card.",
        "Reps and managers can hand a call to their own manager; owners and admins can hand it to anyone."],
       "/app/leads", keywords="hand over transfer call manager live call escalate", perm="calls.place"),
    _a("first-call-speed", "calls", "First-call speed (the 60-second clock)",
       "Fresh leads go cold fast, so the CRM times the first call.",
       ["When a fresh lead reaches a rep, a clock starts (60 seconds by default) and the rep gets a Call now pop-up.",
        "Any outgoing call stops it, answered or not, through the company number or logged by hand.",
        "If time runs out the lead is flagged late, and the rep and their manager are told.",
        "Leads after office hours start their clock when the office opens."],
       "/app/settings/first-call", keywords="first call speed sla 60 seconds clock late timer call now popup response time",
       tips=["The owner sets the time limit and alerts in Settings, First-call speed."]),
    _a("connect-calling", "calls", "Connect company calling (Exotel)",
       "One company number for every call.",
       ["Open Integrations and connect Exotel with your account details (Account SID, API key and token are in Exotel under Settings, API Settings). Not sure where a value comes from? Hover over (or tap) the small i beside its name.",
        "Choose the fallback person, ring time, whether to record calls and whether new numbers become leads.",
        "Each rep needs their own phone number saved in their profile so the CRM can ring them."],
       "/app/integrations", keywords="exotel connect calling setup integration company number virtual number", perm="integrations.manage"),

    # ---- WhatsApp and email -----------------------------------------------------------------------------------------------
    _a("send-whatsapp", "messages", "Send a WhatsApp message",
       "Message buyers from the company's WhatsApp Business number.",
       ["Press WhatsApp on a lead or client.",
        "Within 24 hours of the client's last message you can send anything: text, photos, brochures and floor plans. Photos and files you send show as a picture or file card in the chat.",
        "After 24 hours Meta only allows an approved template, so choose one from the list.",
        "The chat looks like WhatsApp: their messages on the left, yours in green on the right, with the time and ticks in the corner (one grey tick sent, two grey delivered, two blue read).",
        "Type in the box at the bottom and press Enter or the green send button. The smiley adds an emoji, the speaking-head button inside the box types what you say, and the paperclip opens Template.",
        "To send a voice note, press the green mic when the box is empty, speak, then press send. The bin throws it away. Voice notes can go only within 24 hours of the client's last message, and stop at 5 minutes.",
        "The search and ⋮ buttons at the top search the chat, switch to a template, or jump to the latest message.",
        "Replies come back to the lead's timeline. A colleague's message shows their name on top, automatic ones say Automation, and campaign messages show “Campaign · its name”.",
        "If a send fails, the message says why. “Not on the allowed list” means WhatsApp is still on Meta's test number: add the client's number in Meta's API Setup or connect your real number. “Couldn't be found in file storage” means the file must be uploaded again. “Reconnect WhatsApp” means the owner should connect it again in Integrations."],
       "/app/leads", keywords="couldn't send failed test number allowed list reconnect whatsapp message send template 24 hour window chat reply brochure ticks blue read delivered emoji search voice note record audio mic"),
    _a("whatsapp-photos", "messages", "See photos, videos and stickers a client sends",
       "Photos, videos, stickers, voice notes and documents from a client show right in the WhatsApp chat.",
       ["Open the WhatsApp tab on the lead or client. A photo or sticker shows in its bubble, with any caption under it.",
        "Press a photo or sticker to see it big, then press Download to save it.",
        "Press a video or voice note to play it, and a document to download it.",
        "New files also appear on the lead's or client's Files, marked as from WhatsApp.",
        "Only people who can see that lead can open its files."],
       "/app/leads", keywords="whatsapp photo image picture video sticker voice note audio document pdf attachment media not showing visible download",
       tips=["WhatsApp doesn't send the file itself, only a link the CRM must fetch, so a new photo can take a few seconds to appear. If it says it couldn't get it, press the retry arrow.",
             "Files over 25 MB, unusual file types, and files older than about 30 days (WhatsApp deletes them) can't be shown. Open them in WhatsApp on your phone.",
             "Files that arrived before this feature was added only show as [Photo] or [Sticker] and can't be brought back.",
             "If a photo or sticker that showed before stops loading, the CRM's saved copy was lost (for example the server was reset). Opening it fetches it again from WhatsApp while WhatsApp still has it (about 30 days); after that it says so.",
             "Kept files count towards your plan's storage."]),
    _a("connect-whatsapp", "messages", "Connect WhatsApp Business",
       "Each company connects its own WhatsApp Business number.",
       ["Open Integrations, WhatsApp, and press Connect WhatsApp.",
        "Paste the details from Meta: Phone number ID, WhatsApp Business Account ID, access token and app secret. Not sure where to find one? Hover over (or tap) the small i beside its name and it tells you exactly where in Meta for Developers to look.",
        "Copy the callback URL and verify token into Meta so replies reach the CRM."],
       "/app/integrations", keywords="whatsapp connect setup meta business api token integration", perm="integrations.manage"),
    _a("send-email", "messages", "Send email from the CRM",
       "Emails go out from the company's email account under your own name, and are logged.",
       ["Press Email on a lead or client, or use Send email from search.",
        "Write it or pick a template; send.",
        "If sending fails you are told plainly; nothing is marked sent unless it was.",
        "Sent and received emails are in Inbox."],
       "/app/inbox", keywords="email mail send template compose inbox gmail outlook", perm="emails.create"),
    _a("connect-email", "messages", "Connect the company email",
       "The owner connects the company email once; everyone's CRM email then goes through it.",
       ["Open Settings, Email & templates.",
        "Connect the company account and send a test. For Gmail use an app password, not the normal password. Not sure where a value comes from? Hover over (or tap) the small i beside its name.",
        "Templates are kept on the same page."],
       "/app/settings/email", keywords="email connect company smtp gmail outlook setup templates", roles=ADMINS, perm="settings.manage"),
    _a("welcome-messages", "messages", "Welcome messages for new leads",
       "An optional hello on WhatsApp and email the moment a lead arrives.",
       ["The owner turns it on in Settings, Welcome messages, and picks the WhatsApp template and email.",
        "Each new lead gets at most one per channel, naming the rep who was assigned.",
        "Leads waiting for review don't get one until they are accepted. Failures are shown as failures."],
       "/app/settings/welcome", keywords="welcome message auto reply greeting new lead automatic whatsapp email", roles=ADMINS, perm="settings.manage"),

    _a("whatsapp-campaigns", "messages", "Send a WhatsApp campaign to many buyers",
       "One approved WhatsApp message to a filtered group of leads and clients, now or at a set time. Only the owner can send campaigns.",
       ["Open Campaigns (under More) and press New campaign.",
        "1 Who gets it: pick Leads, Clients or Both and filter by status, source, project, area, budget, tags or rep. The box on the right shows how many will get it and who is left out and why.",
        "Choose the consent rule: only people who allowed WhatsApp offers, or also people who enquired recently. Each choice shows its count.",
        "2 What it says: choose an approved template and fill each blank with a field (first name, project, area, rep's name, company) or your own words. Templates with a photo or PDF need the file.",
        "3 When it goes: Send now or Schedule. 4 Check: send a test to your own phone, then Launch.",
        "Watch it on the campaign page: sent, delivered, read, replied, not sent and who stopped offers. Pause, Resume or Cancel the rest at any time."],
       "/app/campaigns", roles=OWNER, perm="campaigns.manage",
       keywords="campaign bulk broadcast mass whatsapp marketing offer launch blast many buyers send all schedule brevo",
       tips=["Messages go out only within your sending hours and up to your daily limit (Campaigns, Settings). The rest carry on the next day.",
             "People with a do-not-contact tag, a +1 number, no mobile, or who got a campaign in the last few days are left out automatically.",
             "Meta charges about ₹0.86 plus GST for each delivered offer message in India; the cost estimate is shown before you launch.",
             "A campaign pauses itself if WhatsApp needs reconnecting, the template stops being approved, Meta rates your number's quality low, or ten messages in a row fail."]),
    _a("whatsapp-templates", "messages", "Write a WhatsApp template and get it approved",
       "Write campaign and update templates in the CRM and send them to Meta for approval.",
       ["Open Campaigns, Templates, and press New template.",
        "Pick the language and type: Marketing for offers and launches, Update for something the buyer asked for.",
        "Add an optional header (a line, a photo or a PDF), the message with blanks like {{1}} (use Add a blank), a sample for each blank, an optional footer and buttons.",
        "Keep the “Stop promotions” button on for marketing templates. Press Send for approval; Meta answers within minutes, at most a day.",
        "If Meta rejects it, the reason is shown on the card. Edit it and press Send again. Approved templates can't be edited; make a copy."],
       "/app/campaigns/templates", roles=OWNER, perm="campaigns.manage",
       keywords="template whatsapp approval meta write create new marketing utility rejected header button stop promotions",
       tips=["Don't start or end the message with a blank, don't use short links like bit.ly, and link only to your own website.",
             "Templates made in Meta's WhatsApp Manager show up too and can be used in campaigns."]),
    _a("whatsapp-offers-consent", "messages", "Record who allowed WhatsApp offers",
       "Each lead and client shows whether they allowed WhatsApp offers, so campaigns only go to the right people.",
       ["On a lead or client, open WhatsApp: the WhatsApp offers line shows Allowed, Not asked yet or Stopped, who set it and when. Press Change to update it.",
        "For many at once, tick them in the Leads or Clients list and press WhatsApp offers.",
        "A buyer who replies STOP or taps “Stop promotions” is marked Stopped automatically and never gets another campaign. If they reply START they are allowed again."],
       "/app/leads", perm="leads.update",
       keywords="consent opt in opt out stop unsubscribe allowed offers whatsapp marketing permission dnc"),

    # ---- Projects and flats -----------------------------------------------------------------------------------------------
    _a("add-project", "projects", "Add a project and its towers",
       "A project (society) holds towers, and each tower holds floors of flats drawn as a building.",
       ["Projects, New project: enter the name, builder, type and stage, then where it is. Country and State are lists you can search (type a few letters, like har for Haryana); type the city, region, locality and sector.",
        "Add a tower with its floors and flats per floor; every flat is created for you.",
        "Add the details buyers ask for: RERA number, sizes and floor plans, amenities, photos, a video link and the brochure."],
       "/app/projects?new=1", keywords="project society building tower add new create floors flats", perm="projects.create"),
    _a("bulk-projects", "projects", "Upload many projects at once",
       "Import whole projects with their towers and flats from a CSV or Excel sheet.",
       ["Open Settings, Import & export, and choose projects (or Import projects from search).",
        "Use one row per tower when towers differ.",
        "Country, State, City, Region, Locality and Sector columns fill in where each project is. Each custom project field can have its own column, named like the field.",
        "Check the review, then import. Add photos and brochures afterwards."],
       "/app/settings/data?import=projects", keywords="bulk upload import projects csv excel spreadsheet many societies", perm="data.import"),
    _a("edit-floors", "projects", "Floors with a different number of flats",
       "Towers don't have to be regular.",
       ["Open the project and use Edit floors on the tower.",
        "Add or remove single flats on a floor, add floors on top, or add a one-off flat like a penthouse or shop."],
       "/app/projects", keywords="edit floors uneven different flats per floor add remove flat penthouse shop", perm="projects.update"),
    _a("flat-status", "projects", "Change a flat's status, price or hold it",
       "Click any flat on the building to open it.",
       ["Change status: Vacant, For sale, For rent, On hold, Booked, Sold, Rented or Self occupied.",
        "Hold: pick how long (1 hour to 30 days, default 48 hours) and, if you like, the client. When the hold runs out the flat goes back on sale by itself.",
        "Edit the price, size and facing in Details, and schedule a site visit from the flat.",
        "Winning a deal marks its flat Sold or Rented; losing it frees the flat.",
        "A flat marked Rented shows its rent agreement and when it ends, or an Add button to put one in."],
       "/app/projects", keywords="flat unit status hold booked sold rent price vacant available block", perm="units.update"),
    _a("rent-agreement", "projects", "Add a rent agreement and get renewal reminders",
       "Put in when a tenant's agreement ends, and the CRM reminds you in time to renew it.",
       ["Open Rentals (under More) and press Add agreement, or open a flat marked Rented and press Add.",
        "Pick the flat (or type the address), the tenant, the start and end dates and the rent. The end date starts at 11 months; change it if yours is different.",
        "Looked after by is the person who gets the reminders. Reps add agreements for themselves; a manager can pick someone who reports to them.",
        "Before the end date you get a notification and a Renewal task in your Daily Plan, which also pops up as a reminder: 60, 30, 15 and 7 days before, "
        "on the day it ends, and once more the day after if nothing was decided.",
        "If it is still undecided 15 days before the end, your manager is told too (the person you report to, else the owner and admins)."],
       "/app/rentals", keywords="rent rental agreement lease tenant expiry expire end renewal renew reminder landlord kiraya 11 months",
       tips=["Ending soon lists the undecided ones in date order; ones that already ended are counted in red at the top.",
             "Reminders come once the office opens, on working days. Changing the end date starts them over."],
       perm="units.create"),
    _a("rent-renewal", "projects", "Renew a rent agreement or let it go",
       "Deciding is what stops the reminders.",
       ["Open Rentals and find the agreement (a reminder's link opens it for you).",
        "Press Renew, pick the new end date and the new rent. A new agreement starts the day after the old one ends, with its own reminders.",
        "Or open the ... menu and choose Not renewing, with a reason if you like. The reminders stop and the renewal task closes.",
        "Changed your mind? Back to not decided starts the reminders again. Edit fixes dates, rent or who looks after it."],
       "/app/rentals", keywords="renew renewal rent agreement extend not renewing tenant leaving vacate lease end",
       tips=["Renewed and Not renewing keep the history of every agreement on a flat."], perm="units.update"),
    _a("rent-reminder-settings", "projects", "Choose when rent reminders go out",
       "The owner sets this once for the whole team.",
       ["Open Settings, Rentals.",
        "Pick the days before the end that people are reminded (60, 30, 15 and 7 by default), and switch the reminder on the day and the day after on or off.",
        "Make a renewal task puts a follow-up in their Daily Plan each time.",
        "Tell their manager sets how close to the end their manager hears about an undecided agreement (15 days by default), or switch it off."],
       "/app/settings/rentals", keywords="rent reminder settings days before expiry escalate manager notify rental renewal", roles=ADMINS, perm="settings.manage"),
    _a("project-details", "projects", "Project details and the cover photo",
       "The project page keeps the building in view; the details open in a popup.",
       ["Press Details on the project page to see RERA, sizes, floor plans, amenities, photos, the video and the brochure.",
        "Edit project details to change them, including the name, builder and location. The owner picks which photo is the cover.",
        "The location and any custom project fields show at the bottom of Details, under Location and More details."],
       "/app/projects", keywords="details popup brochure rera amenities floor plan photos video cover photo edit location name custom fields"),
    _a("find-project", "projects", "Find the right project or flat",
       "Filter the projects list, then find flats inside a project.",
       ["On Projects, press Location to filter by country, state, city, region, locality, sector or project, then by stage, type, flat type and budget; switch between cards and a list.",
        "Custom project fields that are dropdowns or yes/no boxes become filters too.",
        "Inventory in the left menu lists every flat from every project with the same location filters.",
        "Inside a project, filter flats by size and status, or type a flat number in Find a flat."],
       "/app/projects", keywords="search filter projects list budget city area find flat number location state country sector region locality"),
    _a("inventory", "projects", "See every flat in one list",
       "Inventory lists every flat from every project, so you can find what's free in a place without opening each project.",
       ["Open Inventory from the left menu (on a phone, under More).",
        "Press Location to pick a country, state, city, region, locality, sector or project, then filter by status, flat type and budget.",
        "Sort by project, price or size. Tap a flat to open it on its building, where you can hold it, change its price or share it."],
       "/app/inventory", keywords="inventory all flats units stock available list filter location city state sector project vacant for sale",
       perm="units.read"),
    _a("project-custom-fields", "projects", "Add your own fields to projects",
       "The owner can add fields like Land parcel, Facing park or Approvals to every project.",
       ["Settings, Custom fields, then the Projects tab. Press Add field, name it and pick a type: text, number, money, date, dropdown, multi-select, yes/no, link, email or phone.",
        "The field shows on New project (step 2), in Edit project details and under More details in the project's Details.",
        "Dropdown, multi-select and yes/no fields become filters on the Projects list. Bulk upload reads a column named like the field."],
       "/app/settings/custom-fields", keywords="custom fields projects own field add extra column land parcel approvals facing park",
       tips=["Custom fields depend on your plan. If Add field is greyed out, see Plan and billing."], perm="settings.manage"),

    # ---- Sharing with buyers ----------------------------------------------------------------------------------------------
    _a("suggestions", "sharing", "Flats and societies to suggest",
       "From a lead's needs, the CRM suggests what fits.",
       ["Fill the lead's budget, size, areas and project.",
        "The lead page shows flats that fit (by budget, size and project) and societies in their preferred areas."],
       "/app/leads", keywords="suggest match matching flats fit lead requirement recommend societies"),
    _a("compare-flats", "sharing", "Compare flats and send a PDF",
       "Put flats side by side and share one PDF.",
       ["Press Compare on a project and pick flats, or New comparison from search.",
        "Choose what to show (prices, only differences).",
        "Share sends it on WhatsApp or email, or download the PDF."],
       "/app/compare", keywords="compare flats side by side pdf share whatsapp email shortlist", perm="units.read"),
    _a("compare-societies", "sharing", "Compare societies",
       "Compare several projects with the layouts and photos you pick, in one PDF.",
       ["Press Compare society on each project page (or Compare societies from search).",
        "Pick the layouts, floor plans and photos to include.",
        "Share it on WhatsApp or email."],
       "/app/compare?tab=societies", keywords="compare societies projects layouts photos pdf share", perm="projects.read"),
    _a("society-page", "sharing", "Share a society page link",
       "A no-login page with photos, layouts, floor plans and the brochure, with your name as the contact.",
       ["On a project, press Share (Share… on a phone).",
        "Send the link on WhatsApp or email, or copy it.",
        "You get an alert when the client opens it."],
       "/app/projects", keywords="society page link share public no login brochure client opened alert"),

    # ---- Clients and deals ------------------------------------------------------------------------------------------------
    _a("convert-lead", "deals", "Convert a lead into a client",
       "One click turns an interested buyer into a client and, if you like, a deal.",
       ["Open the lead and press Convert to client.",
        "Add a deal for the flat at the same time.",
        "The lead becomes Became a client and keeps its full history."],
       "/app/leads", keywords="convert client contact customer deal became client", perm="leads.convert"),
    _a("pipeline", "deals", "Move a deal through the pipeline",
       "Pipeline shows deals as cards by stage; drag a card to move it.",
       ["Default stages: Enquiry, Site Visit, Shortlisted, Negotiation, Token Paid and Closed (won).",
        "Drag a card to the next stage, or change the stage on the deal page.",
        "Mark it won and the flat becomes Sold or Rented, with a money celebration. Mark it lost with a reason and a held or booked flat is freed."],
       "/app/pipeline", keywords="deal pipeline stage kanban won lost drag token negotiation close", perm="deals.update",
       tips=["Owners can rename stages and change their percentages in Settings, Pipelines & stages."]),
    _a("deal-won-celebration", "deals", "Celebrate a won deal",
       "Win a deal and money rains down with a cha-ching sound, once per deal.",
       ["Drag the deal to Closed (won) or pick that stage on the deal page.",
        "Notes and coins fall, a cash-register sound plays and a card shows the amount, your target progress and any new badge.",
        "It happens only once per deal: refreshing the page or reopening and winning the same deal again doesn't repeat it.",
        "Everyone else in the team gets a small pop-up that you won the deal."],
       "/app/pipeline", keywords="celebration celebrate money rain cash register cha ching sound won deal party coins notes animation", perm="deals.close",
       tips=["Turn the sound, the falling money or teammates' pop-ups off for yourself in Settings, Motivation & targets.",
             "With Less motion on, the card and sound still come but the money doesn't fall."]),
    _a("your-month", "deals", "Your month, streak and badges",
       "The gold My month button next to Customize on Home opens what you sold this month against your target.",
       ["The button shows how close you are to your target. Press it to see your deals, streak and badges.",
        "Your amounts show as ₹ ••••• until you press the eye icon next to them; they show for 5 seconds and hide again.",
        "The streak counts the days in a row you did something in the CRM: a call, a note, a visit or an update.",
        "Badges are earned for good: first sale, 5, 10, 25 and 50 deals, and ₹1 crore and ₹10 crore sold.",
        "The leaders list shows each person's active leads, deals closed this month and hot leads, never their money."],
       "/app", keywords="target month streak badge badges leaderboard leaders rank best month motivation progress goal"),
    _a("clients-builders", "deals", "Clients and builders",
       "Clients are people who became clients; Builders are developers and firms.",
       ["Clients has everyone you converted, with their full history.",
        "Builders (under More) holds developers and companies, linked to clients and deals."],
       "/app/contacts", keywords="clients contacts builders companies developer firm"),

    # ---- Calendar and follow-ups ------------------------------------------------------------------------------------------
    _a("site-visit", "plan", "Schedule a site visit",
       "Book a visit from the lead, the flat or the calendar.",
       ["On the lead, press Schedule meeting and pick Site visit; link the project and flat.",
        "Or click a flat and use Visit, or Calendar, Schedule event.",
        "After the visit, note how it went so Do this next moves on."],
       "/app/calendar", keywords="site visit schedule meeting calendar appointment show flat visit", perm="meetings.create"),
    _a("daily-plan", "plan", "Daily Plan and to-dos",
       "Everything due today for you, in one list.",
       ["Daily Plan shows today's tasks, follow-ups and overdue items; the number on the menu is what's due.",
        "Add a to-do with C, Add to-do, or Create task on a lead.",
        "Tick it off when done."],
       "/app/tasks", keywords="daily plan task to do todo follow up today overdue reminder list", perm="tasks.read"),
    _a("reminders", "plan", "Reminder pop-ups",
       "Anything with a time gets a pop-up for its person a few minutes before.",
       ["Site visits, meetings, calls, follow-ups and tasks all remind you, with a soft chime.",
        "Open it, snooze it or mark it done; Dismiss unlocks after a few seconds.",
        "Meeting reminders also go by email.",
        "The owner sets the timings, sound and which kinds pop up in Settings, Reminders, and can see who saw or ignored each one."],
       "/app/settings/reminders", keywords="reminder popup alert notification chime snooze dismiss"),
    _a("notifications", "plan", "Notifications",
       "The bell shows what needs you: new leads, client page opens, approvals.",
       ["Open the bell at the bottom of the left menu (top right on a phone).",
        "Choose what you get by email or in the app in Settings, Notifications."],
       "/app/settings/notifications", keywords="notification bell alert email settings"),

    # ---- Attendance -------------------------------------------------------------------------------------------------------
    _a("check-in", "attendance", "Check in and check out",
       "Mark your day from the CRM, on your phone at a site or at the office.",
       ["Press Check in at the top of any page when you start.",
        "Allow location if asked; it is saved with the check-in.",
        "Press it again to check out. Hours worked are counted for you.",
        "Your day shows as present, late or half day in My attendance."],
       "/app/attendance", keywords="attendance check in check out present late office hours punch"),
    _a("portal-time", "attendance", "99acres time after check-in",
       "Your company can ask sales reps to spend a few minutes on 99acres before the CRM opens each day.",
       ["After your first check-in of the day you may see a 99acres time screen with a stopwatch that counts up from 00:00.",
        "Press Open 99acres and follow the Steps to do on 99acres listed on the right: reply to enquiries, refresh your listings and check them.",
        "When the stopwatch reaches the minutes your company set, the CRM opens by itself. Refreshing the page or checking in again later the same day doesn't start it again.",
        "Managers, admins and the owner never see it."],
       "/app/attendance", keywords="99acres time lock locked stopwatch timer countdown steps check in portal listings refresh crm closed blocked wait",
       tips=["The owner turns it on, picks 5, 10 or 15 minutes and the 99acres page to open in Settings, Attendance, 99acres time. It is off until then.",
             "The CRM only times it and notes when Open 99acres was pressed, shown on Attendance, Team today. It can't see what was done on 99acres."]),
    _a("apply-leave", "attendance", "Apply for leave",
       "Ask for days off; your manager approves.",
       ["Open Attendance and press Apply for leave.",
        "Pick the dates, type of leave and a reason.",
        "Your manager approves or rejects it under Leave requests, and it shows in the register."],
       "/app/attendance?tab=leave", keywords="leave holiday absent off day apply request chhutti sick"),
    _a("team-attendance", "attendance", "See the team's attendance",
       "Who is in today, the monthly register and payroll download.",
       ["Attendance, Team today shows who checked in, came late or is on leave.",
        "Monthly register shows the whole month; download it as CSV for payroll.",
        "Office hours and leave rules are set in Settings, Attendance."],
       "/app/attendance?tab=team", keywords="team attendance register monthly payroll csv who is in late", roles=MANAGERS, perm="team.read"),
    _a("locations", "attendance", "Team locations",
       "While someone has the CRM open and has allowed it, their location is noted every 30 minutes.",
       ["Attendance, Locations shows each person's last location and their day on a map.",
        "The owner can set 15, 30 or 60 minutes, or off, in Settings, Attendance.",
        "The owner is never tracked, and locations are kept for 90 days."],
       "/app/attendance?tab=locations", keywords="location gps map tracking where field rep live trail", roles=ADMINS),

    # ---- Reports and the owner's view -------------------------------------------------------------------------------------
    _a("dashboard", "owner", "The home dashboard",
       "Home switches between the whole team and just you.",
       ["Use Team or Me at the top of Home.",
        "See Do this next, first-call speed and your day at a glance. The My month button opens your month against your target."],
       "/app", keywords="home dashboard team me overview numbers"),
    _a("reports", "owner", "Reports",
       "Each report answers one question, as a chart or a table.",
       ["Open Reports (under More): revenue, sales by agent, new leads, site visits, projects, deals in progress, inventory, conversion, forecast, team, closing speed, new clients and activity.",
        "Pick the date range.",
        "Export as CSV or PDF, or have it emailed daily, weekly or monthly."],
       "/app/reports", keywords="report analytics revenue conversion source performance export pdf csv schedule email", perm="reports.read"),
    _a("audit-log", "owner", "Audit log: who changed what",
       "Every change is recorded, including every phone number revealed.",
       ["Open Settings, Audit log.",
        "Filter by person or record to see what changed and when."],
       "/app/settings/audit", keywords="audit log history who changed deleted reveal track", perm="audit.read"),
    _a("automations", "owner", "Build an automation",
       "When something happens, do these steps.",
       ["Open Automations (under More), New automation, or describe it in words.",
        "Pick the trigger: lead created, form submitted, deal created or moved, task completed and more.",
        "Add up to 20 steps, including waits and AI steps. Test run it, then switch it on.",
        "Every run is logged with each step's result."],
       "/app/automations", keywords="automation workflow trigger rule auto when then steps", perm="automations.create"),

    # ---- AI assistant -----------------------------------------------------------------------------------------------------
    _a("ai-ask", "ai", "Ask the assistant",
       "Ask about your leads, flats, visits and reports in plain words, in English, Hindi or Hinglish.",
       ["Open it with the ✨ button at the bottom right, Ctrl J (⌘J), or AI Assistant under More.",
        "Ask, for example: Who needs a call today? or Which deals are likely to close this month?",
        "It answers from your CRM's data, with links to the records."],
       "/app/ai", keywords="ai assistant ask question chat chatgpt claude gemini", perm="ai.use"),
    _a("ai-actions", "ai", "Let the assistant prepare changes",
       "It never changes anything on its own: it shows a card and you approve it.",
       ["Say what you want, for example: Move Priya to Interested and remind me Friday.",
        "Check the card, then press Approve, Edit or Cancel.",
        "You can undo for 30 seconds."],
       "/app/ai", keywords="ai do it for me change update approve card undo", perm="ai.use"),
    _a("ai-key", "ai", "Connect an AI key",
       "Each company brings its own key. Without one, the assistant runs in basic mode on simple rules.",
       ["Open Settings, AI assistant.",
        "Pick OpenAI, Anthropic, Gemini or OpenRouter, paste the key and press Test & save. The small i beside the key box says where to create one at that company.",
        "Switch single features off and set monthly limits on the same page.",
        "If the assistant says it couldn't answer, read the message: it names the AI company and model that had the problem. Leave the model boxes blank to use the recommended models, or pick another model.",
        "Basic mode (simple rules, no AI) is only used when no key is connected."],
       "/app/settings/ai", keywords="ai key api connect openai anthropic gemini openrouter basic mode settings limit couldn't answer error model", roles=ADMINS, perm="settings.manage"),
    _a("ai-extras", "ai", "Other AI helpers",
       "Smaller helpers across the CRM.",
       ["Capture with AI on Leads, and Log by voice on a lead after a visit.",
        "My day: a morning plan with one-tap actions.",
        "Summarize on a lead, email drafts, WhatsApp reply suggestions and Write listing on a project."],
       "/app/ai?tab=day", keywords="my day briefing summarize voice log write listing email draft whatsapp helper", perm="ai.use"),

    # ---- Settings and team ------------------------------------------------------------------------------------------------
    _a("field-info-tips", "settings", "Find where a setting comes from",
       "Fields that need a value from another company (Meta, Exotel, 99acres, Google, Slack, your email host or AI provider) have a small i beside their name.",
       ["Hover over the i with the mouse, tap it on a phone, or press Tab to reach it and it opens.",
        "It says exactly where to find that value, for example Meta for Developers, your app, App settings, Basic, App secret.",
        "You'll see them on Integrations (WhatsApp, Exotel, 99acres, Slack, webhooks) and in Settings: Email, AI assistant, Welcome messages and the workspace logo."],
       "/app/integrations", keywords="i icon info tooltip hint where find key secret token sid password app password smtp help field"),
    _a("invite-team", "settings", "Invite your team",
       "Add people, give them a role and say who they report to.",
       ["Open Settings, Team, and invite a teammate.",
        "Enter their email and choose a role, then Send invitation. They get an email to join.",
        "Set who each person reports to in the Reports to column; change roles or remove people on the same page."],
       "/app/settings/team", keywords="invite team user member staff employee add remove reports to manager", roles=ADMINS, perm="team.manage"),
    _a("custom-roles", "settings", "Roles and permissions",
       "Change what each role can see and do.",
       ["Open Settings, Roles & permissions.",
        "Edit a role's permissions, or make a custom role (custom roles need the Business plan)."],
       "/app/settings/roles", keywords="role permission custom access rights", roles=ADMINS, perm="roles.manage"),
    _a("appearance", "settings", "Change how the CRM looks",
       "The owner picks one look for everyone; employees may change their own view if the owner allows it. Everyone can always pick light or dark.",
       ["Open Settings, Appearance & language.",
        "Choose liquid glass or simple, normal, large or extra large text, sunlight mode, bold text, spacing, light or dark, the colour and less motion.",
        "One button sets everything up for site visits in bright sun.",
        "Less motion stops the moving pictures, including the light that sweeps across a tower.",
        "The owner decides whether employees may change their own view.",
        "Light or dark is always your own choice, even when the owner has switched that off: pick it in Settings, Appearance & language, or press Dark mode or Light mode in the menu under your name. "
        "The owner's choice is only where everyone starts."],
       "/app/settings/appearance", keywords="appearance theme dark light mode night text size bigger font sunlight colour look simple glass style"),
    _a("language", "settings", "Change the language",
       "See the CRM in English, Hindi, Hinglish or Punjabi. It is always your own choice.",
       ["Press your name at the bottom of the left menu, then Language, and pick one. Or open Settings, Appearance & language.",
        "Your choice is saved on your account, so it follows you to every phone and computer.",
        "Before you log in, use the language button at the top of the login page or the website.",
        "The owner sets the Starting language for your team on the same page: what people see until they pick their own. It never locks anyone's choice.",
        "Dates keep the day, month, year order with English digits, and amounts keep the Indian style, like ₹1,25,000.",
        "WhatsApp messages and emails to clients go out exactly as you write them; the language only changes the words on your screen."],
       "/app/settings/appearance", keywords="language hindi hinglish punjabi english bhasha translate change words script gurmukhi devanagari"),
    _a("assign-training", "settings", "Choose your team's training and see their progress",
       "Pick which tutorials and practice tasks new reps must finish, and see who has done them.",
       ["Open Settings, Training. Tick the tutorials from the library; Find your way, Leads, Calls and Follow-ups are ticked to start with.",
        "Choose who must do them (sales reps to start with) and whether the CRM waits until they finish or only reminds them.",
        "Training workspace (on to start with): each person trains in their own practice copy with made-up data, deleted when they finish. Nothing from it reaches a buyer.",
        "Under Practice tasks, tick what they must do there, like Add a new lead or Hold a flat. Tasks their role can't do are skipped.",
        "Only people who join from now on are asked. Turn on Existing team too to ask everyone already working.",
        "The list shows each person's status, how much is done, their points and level, and Practising while their training workspace is open.",
        "Press Timeline to see every step one person took, with times and points. Press Remind to send an in-app and email reminder (once an hour at most)."],
       "/app/settings/training", keywords="training assign tutorials reps progress track complete remind nudge course onboarding new joiner practice workspace sandbox points timeline", roles=OWNER),
    _a("set-targets", "settings", "Set monthly targets and celebrations",
       "Give each person a monthly sales target and choose what the team sees when a deal is won.",
       ["Open Settings, Motivation & targets.",
        "Under For the whole team, switch the money celebration, the cash-register sound, teammates' wins and the leaderboard on or off.",
        "Under Monthly targets, enter a sales value or a number of deals for each person.",
        "Under Different for someone, give one person their own target; Same as team puts them back."],
       "/app/settings/motivation", keywords="target targets quota goal monthly celebration sound leaderboard motivation switch off", roles=ADMINS, perm="settings.manage",
       tips=["Each person can still turn the sound or the falling money off for themselves on the same page."]),
    _a("profile", "settings", "Your profile and password",
       "Your name, photo, phone and sign-in security.",
       ["Settings, Profile & preferences for your name, photo and phone (needed for company calling).",
        "Settings, Security for your password and two-step sign-in."],
       "/app/settings/profile", keywords="profile name photo password security two factor 2fa phone"),
    _a("pipeline-settings", "settings", "Statuses, stages, fields and tags",
       "Shape the CRM to how your company sells.",
       ["Settings, Lead statuses: rename, recolour or add statuses.",
        "Settings, Pipelines & stages: rename stages and set their percentages.",
        "Settings, Custom fields and Tags: add your own fields (for leads, contacts, companies, deals and projects) and labels."],
       "/app/settings/lead-statuses", keywords="custom fields tags statuses stages pipeline configure", roles=MANAGERS),
    _a("integrations", "settings", "Integrations",
       "Connect the services you use.",
       ["Open Integrations (under More).",
        "WhatsApp, Exotel calling, 99acres, Google, Slack, webhooks and more each have a card with Connect.",
        "Some cards (Teams, Zoom, Mailchimp, Meta Lead Ads, Google Analytics) are demo-only for now."],
       "/app/integrations", keywords="integrations connect 99acres google slack webhook zapier", perm="integrations.manage"),
    _a("export-data", "settings", "Export your data",
       "Download leads, clients, deals and more.",
       ["Open Settings, Import & export, and choose what to export.",
        "Reports can also be exported as CSV or PDF."],
       "/app/settings/data", keywords="export download backup csv data", perm="data.export"),

    # ---- Account and billing ----------------------------------------------------------------------------------------------
    _a("billing", "account", "Plan and billing",
       "Each company starts on a free trial with everything on.",
       ["Open Billing & plan to see your plan, usage and invoices, and to change plan.",
        "If a payment fails there is a short grace period, then the account is restricted: you can still log in, pay and export.",
        "Your data is never deleted for non-payment."],
       "/app/billing", keywords="billing plan upgrade payment invoice subscription trial price restricted", roles=OWNER, perm="billing.manage"),
    _a("workspaces", "account", "Switch or create a workspace",
       "One login can belong to several companies.",
       ["Click the company name at the bottom of the left menu.",
        "Pick another workspace, or Create workspace."],
       "/app", keywords="workspace switch company another create multiple"),
    _a("privacy-policy", "account", "Privacy policy",
       "How CRM Wala handles your company's information and your clients' details.",
       ["Open Privacy Policy at the bottom of the website, or from the sign-in and sign-up pages.",
        "It says what is collected, why, which providers get data (WhatsApp, calling, email, AI, portals), how long it is kept and how it is protected.",
        "Your company decides what goes into the CRM about your clients. If a client asks to see, correct or delete their details, the owner handles it, or writes to the privacy contact named in the policy."],
       "/privacy", keywords="privacy policy data protection personal data delete my data cookies legal dpdp gdpr consent"),
    _a("support", "account", "Contact support",
       "When the guide and the chat don't help.",
       ["Email support@crmwala.com, or use Contact support in the Help menu.",
        "Say what you were trying to do and what you saw."],
       "/app/help", keywords="support contact help email problem bug issue human"),
]

BY_ID = {a["id"]: a for a in ARTICLES}

# ---- Search ------------------------------------------------------------------------------------------------------------------
# Kept the same as `searchGuide` in apps/web/src/components/help/guide.ts so the page and the chat find the same articles.

STOP = set("a an the and or to of in on for with how do does i my me we our you your is are be can what where when which who why it this that "
           "there then also please want need get from at by into as so if any some way use using "
           # Hinglish, Hindi and Punjabi question words
           "kaise kya hai ka ki ke ko mein main mera meri se aur ya karein karna kare kar hota hoti kahan kab kyun "
           "कैसे क्या है हैं का की के को में मैं मेरा मेरी से और या करें करना करे कर होता होती कहाँ कहां कब क्यों पर भी "
           "ਕਿਵੇਂ ਕੀ ਹੈ ਹਨ ਦਾ ਦੀ ਦੇ ਨੂੰ ਵਿੱਚ ਮੈਂ ਮੇਰਾ ਮੇਰੀ ਤੋਂ ਅਤੇ ਜਾਂ ਕਰੋ ਕਰਨਾ ਕਰੇ ਕਰ ਕਿੱਥੇ ਕਦੋਂ ਕਿਉਂ ਵੀ".split())
SYNONYMS = {"enquiry": "lead", "enquiries": "lead", "customer": "client", "buyer": "lead", "unit": "flat", "apartment": "flat", "society": "project",
            "building": "project", "number": "phone", "mobile": "phone", "hidden": "masked", "hide": "masked", "chhutti": "leave", "holiday": "leave",
            "theme": "appearance", "font": "text", "employee": "team", "staff": "team", "user": "team", "agent": "rep", "salesperson": "rep",
            "punch": "check", "booking": "deal", "sale": "deal", "price": "price", "assign": "assign", "assigned": "assign"}
WORD = re.compile(r"[a-z0-9]+|[\u0900-\u097f]+|[\u0a00-\u0a7f]+")  # English letters, Devanagari (Hindi), Gurmukhi (Punjabi)


def _stem(w: str) -> str:
    if not w.isascii():
        return w
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> list[str]:
    out = []
    for w in WORD.findall((text or "").lower()):
        if w in STOP or len(w) < 2:
            continue
        w = _stem(SYNONYMS.get(w, w))
        out.append(SYNONYMS.get(w, w))
    return out


# ---- In other languages ------------------------------------------------------------------------------------------------------
# The guide is written in English; app/i18n holds each language's wording. Search looks at both, so English words still find
# the right article when the screens are in Hindi or Punjabi.

LANG_NAMES = {"en": "English", "hi": "Hindi", "hi-Latn": "Hinglish (Hindi in English letters)", "pa": "Punjabi (Gurmukhi)"}


def _localise(a: dict, lang: str) -> dict:
    if lang == "en":
        return a
    return {**a, "title": tr(a["title"], lang), "summary": tr(a["summary"], lang), "steps": [tr(x, lang) for x in a["steps"]],
            "tips": [tr(x, lang) for x in a["tips"]], "keywords": " ".join(filter(None, [a["keywords"], tr(a["keywords"], lang) if a["keywords"] else ""]))}


@functools.cache
def _guide(lang: str) -> tuple[list[dict], dict[str, dict], dict[str, tuple[set, set, set]], dict[str, int]]:
    arts = [_localise(a, lang) for a in ARTICLES]
    en = {a["id"]: a for a in ARTICLES}
    index = {a["id"]: _fields(a, en[a["id"]]) for a in arts}
    df: dict[str, int] = {}
    for t, k, b in index.values():
        for w in t | k | b:
            df[w] = df.get(w, 0) + 1
    return arts, {a["id"]: a for a in arts}, index, df


def articles(lang: str = "en") -> list[dict]:
    return _guide(lang)[0]


def article(aid: str, lang: str = "en") -> dict:
    return _guide(lang)[1][aid]


def areas(lang: str = "en") -> list[dict]:
    return AREAS if lang == "en" else [{**x, "title": tr(x["title"], lang), "blurb": tr(x["blurb"], lang)} for x in AREAS]


def _fields(a: dict, en: dict | None = None) -> tuple[set, set, set]:
    both = [a] if en is None or en is a else [a, en]
    return (set().union(*(tokens(x["title"]) for x in both)), set().union(*(tokens(x["keywords"]) for x in both)),
            set().union(*(tokens(" ".join([x["summary"], *x["steps"], *x["tips"]])) for x in both)))


def score(a: dict, words: list[str], lang: str = "en") -> float:
    """Title hits count most, then keywords, then the text; a word few articles use counts more than a common one."""
    _, _, index, df = _guide(lang)
    title, kw, body = index[a["id"]]
    total = 0.0
    for w in set(words):
        f = 3 if w in title else 2 if w in kw else 1 if w in body else 0
        if f:
            total += f * (1 + math.log(len(ARTICLES) / df[w]))
    return round(total, 3)


def search(query: str, limit: int = 5, lang: str = "en") -> list[tuple[float, dict]]:
    words = tokens(query)
    if not words:
        return []
    scored = [(score(a, words, lang), a) for a in articles(lang)]
    scored = [(s, a) for s, a in scored if s > 0]
    scored.sort(key=lambda t: -t[0])
    return [(s, a) for s, a in scored if s >= scored[0][0] * 0.35][:limit] if scored else []  # drop the long tail of one-word matches


def as_text(a: dict) -> str:
    """One article as plain text for a prompt."""
    lines = [f"[{a['id']}] {a['title']} (page: {a['url']}{'; for: ' + ', '.join(a['roles']) if a['roles'] else ''})", a["summary"]]
    lines += [f"{i}. {s}" for i, s in enumerate(a["steps"], 1)]
    lines += [f"Tip: {t}" for t in a["tips"]]
    return "\n".join(lines)


def public(lang: str = "en") -> dict:
    return {"areas": areas(lang), "articles": articles(lang), "language": lang}
