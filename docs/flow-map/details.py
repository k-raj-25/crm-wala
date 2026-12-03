from lib import Fig


def chain(f, items, x, y, w, h, gap=34, label=None):
    """Left-to-right boxes joined by arrows. items: (title, sub list, cls[, dashed])."""
    for i, it in enumerate(items):
        t, s, c = it[:3]
        f.box(x + i * (w + gap), y, w, h, t, s, c, dashed=len(it) > 3 and it[3], align="center")
        if i:
            f.arrow([(x + i * (w + gap) - gap, y + h / 2), (x + i * (w + gap) - 2, y + h / 2)])


def setup():
    f = Fig("su", 1100, 150, "Getting a company set up: sign up, verify email, onboarding, the workspace is created with defaults, invite the team, connect channels.")
    chain(f, [("Sign up", ["email or Google"], "intake"), ("Verify email", ["link in inbox"], "neutral"),
              ("Onboarding", ["business type, size, goals"], "neutral"),
              ("Workspace ready", ["lead statuses, pipeline,", "roles, 3-day trial"], "sale"),
              ("Invite the team", ["pick a role,", "who they report to"], "owner"),
              ("Connect channels", ["WhatsApp, calling, email,", "99acres, AI key"], "work")], 10, 30, 150, 80, gap=36)
    return f.render()


def intake():
    f = Fig("in", 1100, 470, "Each way a lead can arrive, how it gets in, and what it looks like when it lands.")
    for x, t in ((10, "WHERE FROM"), (300, "HOW IT GETS IN"), (790, "HOW IT LANDS")):
        f.text(x, 18, t, "ch")
    rows = [("99acres", "Owner's 99acres login is checked every 15 min", "also push by 99acres, or forwarded email", "New, rep assigned", "or Awaiting review in review mode", "intake", False),
            ("NoBroker", "Reads NoBroker enquiry emails in the owner's inbox", "first 7 days, then every 15 min", "New, rep assigned", "not live yet", "intake", True),
            ("Website form", "Your form link, or Zapier posting to it", "form submitted automations run", "New, rep assigned", "unassigned in review mode", "intake", False),
            ("WhatsApp", "A message from a number the CRM doesn't know", "matched by phone first", "New, rep assigned", "tag whatsapp", "intake", False),
            ("By hand", "Typed in, or pasted text / photo / voice note", "AI fills name, budget, size, area", "New enquiry", "rep you choose", "intake", False),
            ("CSV import", "Upload, match columns, check every row", "bad rows shown before saving", "Status from file", "welcome sent only if allowed", "neutral", False)]
    for i, (src, how, how2, land, land2, c, dashed) in enumerate(rows):
        y = 32 + i * 72
        f.box(10, y, 230, 58, src, [], "pending" if dashed else "intake", dashed=dashed, tsize=14)
        f.box(300, y, 430, 58, how, [how2], "neutral", dashed=dashed)
        f.box(790, y, 300, 58, land, [land2], c, dashed=dashed)
        f.arrow([(240, y + 29), (298, y + 29)])
        f.arrow([(730, y + 29), (788, y + 29)])
    return f.render()


def statuses():
    f = Fig("st", 1100, 250, "Lead statuses: portal leads wait for review, then New enquiry, Contacted, Interested and Became a client; a lead can leave as Not interested or Lost.")
    f.box(10, 40, 160, 64, "Awaiting review", ["portal leads,", "review mode only"], "warn", align="center")
    f.box(230, 40, 160, 64, "New enquiry", ["most leads start here"], "intake", align="center")
    f.box(450, 40, 160, 64, "Contacted", ["set by hand, or on", "first email sent"], "work", align="center")
    f.box(670, 40, 160, 64, "Interested", ["knows what they want"], "sale", align="center")
    f.box(890, 40, 200, 64, "Became a client", ["Client + Deal made"], "sale", align="center")
    f.arrow([(170, 72), (228, 72)], "accept", 199, 64)
    f.arrow([(390, 72), (448, 72)])
    f.arrow([(610, 72), (668, 72)])
    f.arrow([(830, 72), (888, 72)], "convert", 859, 64)
    f.box(340, 170, 180, 54, "Not interested", ["kept for reports"], "neutral", align="center")
    f.box(580, 170, 180, 54, "Lost", ["kept for reports"], "lost", align="center")
    f.arrow([(90, 104), (90, 197), (338, 197)], "reject", 200, 190, dashed=True)
    for x in (310, 530, 750):
        f.arrow([(x, 104), (x, 150), (x if x < 600 else 670, 150), (x if x < 600 else 670, 168)], dashed=True, head=x != 750)
    f.text(800, 160, "Owners can rename statuses and", "s")
    f.text(800, 175, "add their own in Settings.", "s")
    return f.render()


def calling():
    f = Fig("ca", 1100, 380, "Calls go through the company number (Exotel or Twilio, the owner picks): the rep's phone rings first, then the client, so neither sees the other's number. With Twilio the rep can talk in the CRM instead. Callbacks ring whoever handles the lead.")
    for x, t in ((40, "Rep's phone or CRM tab"), (450, "Company number (Exotel / Twilio)"), (860, "Client's phone")):
        f.box(x, 10, 200, 40, t, [], "neutral", align="center")
        f.arrow([(x + 100, 50), (x + 100, 320)], head=False, cls="lane")
    f.text(10, 82, "CALLING OUT", "ch")
    f.arrow([(140, 100), (548, 100)], "rep presses Call on the lead", 344, 93)
    f.arrow([(552, 130), (142, 130)], "rings rep from company number", 344, 123)
    f.arrow([(552, 160), (958, 160)], "then rings the client", 756, 153)
    f.text(756, 186, "client only sees the company number", "s", "middle")
    f.text(344, 186, "call is logged on the timeline", "s", "middle")
    f.text(10, 222, "CALLING BACK", "ch")
    f.arrow([(958, 240), (552, 240)], "client calls the company number", 756, 233)
    f.arrow([(548, 270), (142, 270)], "rings the lead's rep, else the fallback person", 344, 263)
    f.text(344, 300, "during a live call the rep can hand it to their manager", "s", "middle")
    f.text(344, 315, "(owner and admins can hand it to anyone)", "s", "middle")
    f.text(10, 348, "TWILIO, TALK IN THE CRM", "ch")
    f.text(10, 368, "Rep presses Call and talks with a headset or the computer's mic; callbacks ring in the open CRM tab (and their mobile, if saved). Hand-overs ring the colleague straight away.", "s")
    return f.render()


def whatsapp():
    f = Fig("wa", 1100, 300, "Sending on WhatsApp depends on the 24-hour window; replies come back through Meta to the lead's timeline.")
    f.box(10, 30, 180, 64, "Rep sends from", ["lead or client page"], "work", align="center")
    f.box(260, 30, 230, 64, "Did the client message", ["in the last 24 hours?"], "neutral", align="center")
    f.box(570, 0, 260, 54, "Yes: anything", ["text, voice notes, photos, brochures"], "sale")
    f.box(570, 72, 260, 54, "No: approved template only", ["files go inside a 'media template'"], "warn")
    f.arrow([(190, 62), (258, 62)])
    f.arrow([(490, 50), (530, 50), (530, 27), (568, 27)], "yes", 518, 22)
    f.arrow([(490, 74), (530, 74), (530, 99), (568, 99)], "no", 518, 112)
    f.box(900, 30, 190, 64, "Client's WhatsApp", ["from your business", "number"], "neutral", align="center")
    f.arrow([(830, 27), (865, 27), (865, 52), (898, 52)])
    f.arrow([(830, 99), (865, 99), (865, 72), (898, 72)], head=False)
    f.text(10, 170, "WHEN THE CLIENT REPLIES", "ch")
    chain(f, [("Client replies", ["text, photo, video,", "sticker, voice note, file"], "neutral"), ("Meta sends it to the CRM", ["a file comes as an ID; the", "CRM fetches and keeps it"], "neutral"),
              ("Matched by phone", ["to a lead or client"], "work"), ("Shows in the chat", ["photos open big; only people", "who see the lead see it"], "work")], 10, 190, 200, 58, gap=40)
    f.box(960, 190, 130, 58, "Unknown number", ["becomes a New lead"], "intake", align="center")
    f.arrow([(590, 248), (590, 272), (1025, 272), (1025, 250)], "no match", 860, 267)
    return f.render()


def email():
    f = Fig("em", 1100, 220, "The owner connects the company email once; every rep's email goes out through it under their own name, is tracked, and lands on the timeline.")
    chain(f, [("Owner connects", ["company email, once", "(Settings, Email)"], "owner"), ("Rep writes an email", ["or uses a template,", "or schedules it"], "work"),
              ("Sent via company email", ["rep's own name,", "replies go to the rep"], "neutral"), ("Logged on timeline", ["lead moves to", "Contacted"], "work"),
              ("Opened?", ["open tracking pixel"], "neutral")], 10, 20, 180, 76, gap=46)
    f.box(10, 136, 520, 58, "If sending fails, the rep is told plainly", ["no silent 'sent' when it wasn't delivered"], "lost")
    f.box(570, 136, 520, 58, "Forwarded replies (inbound email link)", ["matched to the lead or client by sender address"], "neutral")
    return f.render()


def inventory():
    f = Fig("iv", 1100, 354, "Projects hold towers, towers hold floors of flats; each flat moves between statuses, and holds and deals change them automatically.")
    chain(f, [("Project / society", ["place, photos, RERA,", "amenities, own fields"], "stock"), ("Sizes and layouts", ["2 BHK 1,250 sq ft…", "with floor plans"], "stock"),
              ("Towers", ["floors can have", "different flat counts"], "stock"), ("Flats", ["001, 101, 1001…", "price, size, facing"], "stock")], 10, 10, 230, 70, gap=46)
    f.text(10, 104, "Projects, flats (Inventory page) and leads filter by country, state, city, region, locality, sector or project. Bulk upload takes the same columns.", "s")
    f.text(10, 118, "Inventory's Filters add project stage and type, tower, unit type, facing, price, rent, area, floor, days in status and custom project fields.", "s")
    f.text(10, 142, "FLAT STATUS", "ch")
    f.box(10, 160, 170, 58, "Vacant", ["not listed yet"], "neutral", align="center")
    f.box(230, 160, 170, 58, "For sale / For rent", ["listed"], "stock", align="center")
    f.box(460, 160, 170, 58, "On hold", ["1 hour to 30 days", "default 48 hours"], "warn", align="center")
    f.box(690, 160, 170, 58, "Booked", ["token paid"], "warn", align="center")
    f.box(920, 160, 170, 58, "Sold / Rented", ["deal won"], "sale", align="center")
    f.arrow([(180, 189), (228, 189)])
    f.arrow([(400, 189), (458, 189)], "hold", 429, 181)
    f.arrow([(630, 189), (688, 189)])
    f.arrow([(860, 189), (918, 189)], "deal won", 889, 181, cls="a2")
    f.arrow([(545, 218), (545, 264), (315, 264), (315, 220)], "hold runs out: back on sale (checked every 10 min)", 430, 284, cls="a2", dashed=True)
    f.arrow([(775, 218), (775, 310), (300, 310), (300, 220)], "deal lost: flat freed", 540, 328, cls="a2", dashed=True)
    f.box(920, 254, 170, 58, "Self occupied", ["lived in by owner"], "neutral", align="center")
    return f.render()


def rentals():
    f = Fig("rn", 1100, 300, "Rent agreements: before one ends, the person looking after it is reminded with a notification and a renewal task, and their manager hears if nothing is decided.")
    f.box(10, 20, 190, 70, "Rent agreement", ["flat or address, tenant,", "rent, start and end date"], "stock", align="center")
    f.box(250, 20, 200, 70, "Reminders before the end", ["60, 30, 15 and 7 days,", "on the day, the day after"], "warn", align="center")
    f.box(500, 20, 210, 70, "Person looking after it", ["notification and a renewal", "task in the Daily Plan"], "work", align="center")
    f.box(760, 20, 150, 70, "Renewed", ["next agreement", "starts on its own"], "sale", align="center")
    f.box(940, 20, 150, 70, "Not renewing", ["reminders stop,", "task closes"], "neutral", align="center")
    f.arrow([(200, 55), (248, 55)])
    f.arrow([(450, 55), (498, 55)])
    f.arrow([(710, 45), (758, 45)], "decided", 734, 38)
    f.arrow([(835, 90), (835, 120), (110, 120), (110, 92)], "the new agreement gets its own reminders", 470, 138, cls="a2", dashed=True)
    f.box(500, 170, 210, 70, "Still undecided", ["15 days before the end,", "or it ended undecided"], "lost", align="center")
    f.arrow([(605, 90), (605, 168)])
    f.box(760, 170, 330, 70, "Their manager is told", ["the person they report to, else the owner and admins"], "owner")
    f.arrow([(710, 205), (758, 205)])
    f.text(10, 190, "Add one from Rentals, or from a flat marked Rented.", "s")
    f.text(10, 208, "Reps see their own; managers their team; the owner all.", "s")
    f.text(10, 270, "Checked every hour, once the office has opened on a working day. Each reminder goes once; moving the end date starts them over. The owner sets the days and who is told in Settings, Rentals.", "s")
    return f.render()


def sharing():
    f = Fig("sh", 1100, 260, "From a lead, the CRM suggests flats and societies; the rep sends a comparison PDF or a society page link by WhatsApp or email and hears when it is opened.")
    f.box(10, 90, 150, 64, "Lead", ["budget, size,", "areas, project"], "intake", align="center")
    f.box(220, 30, 220, 58, "Flats that fit", ["by budget, BHK, project"], "work")
    f.box(220, 156, 220, 58, "Societies to suggest", ["by preferred area and city"], "work")
    f.arrow([(160, 112), (190, 112), (190, 59), (218, 59)])
    f.arrow([(160, 132), (190, 132), (190, 185), (218, 185)])
    f.box(500, 0, 260, 58, "Compare flats", ["side by side, as a PDF"], "work")
    f.box(500, 98, 260, 58, "Compare societies", ["pick layouts and photos, one PDF"], "work")
    f.box(500, 196, 260, 58, "Society page link", ["no login; rep's name as contact"], "work")
    f.arrow([(440, 59), (470, 59), (470, 29), (498, 29)])
    f.arrow([(440, 185), (470, 185), (470, 127), (498, 127)])
    f.arrow([(440, 185), (470, 185), (470, 225), (498, 225)])
    f.box(820, 60, 270, 64, "Sent on WhatsApp or email", ["logged on the timeline"], "neutral", align="center")
    f.arrow([(760, 29), (790, 29), (790, 82), (818, 82)])
    f.arrow([(760, 127), (790, 127), (790, 100), (818, 100)])
    f.arrow([(760, 225), (790, 225), (790, 110), (818, 110)])
    f.box(820, 170, 270, 64, "Client opens the page", ["rep gets an alert"], "sale", align="center")
    f.arrow([(955, 124), (955, 168)])
    return f.render()


def pipeline():
    f = Fig("pi", 1100, 210, "Deal stages with their chance of closing; winning marks the flat sold and losing frees it and keeps the reason.")
    stages = [("Enquiry", "10%"), ("Site Visit", "30%"), ("Shortlisted", "50%"), ("Negotiation", "70%"), ("Token Paid", "90%"), ("Closed (won)", "100%")]
    for i, (s, p) in enumerate(stages):
        x = 10 + i * 182
        f.box(x, 20, 156, 60, s, [f"{p} chance"], "sale" if i == 5 else "stage", align="center")
        if i:
            f.arrow([(x - 26, 50), (x - 2, 50)])
    f.box(10, 130, 330, 58, "Each move", ["can run automations; AI estimates the real chance"], "neutral")
    f.box(380, 130, 330, 58, "Lost (any stage)", ["reason saved; a held or booked flat is freed"], "lost")
    f.box(750, 130, 340, 58, "When a deal is won", ["flat becomes Sold or Rented; money celebration"], "sale")
    f.arrow([(1013, 80), (1013, 128)], cls="a2")
    return f.render()


def motivation():
    f = Fig("mo", 1100, 250, "A won deal sets off a money celebration once, teammates get a pop-up, and Home shows each person's month against their target.")
    chain(f, [("Deal marked won", ["pipeline or deal page"], "sale"), ("First time won?", ["reopened and won again:", "no repeat"], "neutral"),
              ("Money celebration", ["notes and coins fall,", "cha-ching sound, amount card"], "sale"), ("Card lines", ["first sale of the day, target %,", "personal best, new badge"], "work"),
              ("Teammates", ["small pop-up within", "a minute"], "work")], 10, 20, 190, 76, gap=37)
    f.box(10, 140, 330, 76, "Home: My month button", ["progress bar; opens target, streak, badges;", "amounts hidden until the eye is pressed"], "work")
    f.box(380, 140, 330, 76, "Leaders this month", ["active leads, deals closed, hot leads;", "no money; owner can limit to managers"], "owner")
    f.box(750, 140, 340, 76, "Settings, Motivation & targets", ["owner: targets per person, team switches;", "everyone: own sound, money, pop-up switches"], "owner")
    return f.render()


def followups():
    f = Fig("fu", 1100, 180, "Anything scheduled triggers a reminder pop-up for its owner shortly before, and every pop-up and click is logged for the owner.")
    chain(f, [("Scheduled", ["site visit, meeting, call,", "follow-up, task"], "work"), ("On the calendar", ["and Daily Plan"], "work"),
              ("Pop-up before it", ["soft chime; Dismiss unlocks", "after a few seconds"], "warn"), ("Rep acts", ["opens, snoozes or", "marks it done"], "work"),
              ("Logged", ["owner sees who", "ignored what"], "owner")], 10, 20, 180, 76, gap=46)
    f.text(10, 140, "Meeting reminders also go by email (checked every 5 minutes). The owner sets timings, sound and which kinds pop up in Settings, Reminders.", "s")
    return f.render()


def visit_feedback():
    f = Fig("vf", 1100, 260, "A site visit marked done makes a pending feedback survey for the rep; reminders go out until it is filled in, and the pipeline card shows where it stands.")
    chain(f, [("Site visit marked done", ["Site visits tab", "or Visits card"], "work"), ("Feedback Pending", ["Collect feedback task", "in Today's Plan"], "warn"),
              ("Rep fills the survey", ["stars, likes, interest, concerns,", "next step, signature or photo"], "work"), ("Next follow-up?", ["date picked: a follow-up", "task is booked"], "work"),
              ("Follow-up Required", ["until that follow-up", "is done, then Completed"], "sale")], 10, 20, 190, 76, gap=37)
    f.box(10, 150, 330, 76, "Gentle reminders", ["2 hours after the visit, then daily,", "five at most; history on the page"], "warn")
    f.box(380, 150, 330, 76, "Tied to the visit by itself", ["client, project, flat, sales rep;", "shown on the deal's pipeline card"], "neutral")
    f.box(750, 150, 340, 76, "Suggested questions", ["owner and admins keep one list;", "every form shows it"], "owner")
    return f.render()


def privacy():
    f = Fig("pv", 1100, 210, "Phone numbers are masked on the server for anyone without permission; reps still call and WhatsApp through the CRM; reveals are logged.")
    f.box(10, 70, 170, 64, "Client's real number", ["stored once"], "neutral", align="center")
    f.box(260, 0, 240, 58, "Owner, Admin", ["see the full number"], "owner")
    f.box(260, 76, 240, 58, "Manager", ["masked; can Reveal one at a time"], "owner")
    f.box(260, 152, 240, 58, "Sales rep, Viewer", ["sees +91 ••••• •••10 only"], "owner")
    for y in (29, 105, 181):
        f.arrow([(180, 102), (220, 102), (220, y), (258, y)])
    f.box(580, 76, 220, 58, "Each reveal", ["written to the audit log"], "lost")
    f.arrow([(500, 105), (578, 105)])
    f.box(580, 152, 220, 58, "Call / WhatsApp buttons", ["server dials the real number"], "work")
    f.arrow([(500, 181), (578, 181)])
    f.box(860, 76, 230, 134, "Why", ["A rep who leaves can't", "take the client list.", "Owner turns masking", "on or off in Settings."], "neutral")
    return f.render()


def attendance():
    f = Fig("at", 1100, 340, "Daily attendance with location, leave requests approved by managers, a monthly register, location pings every 30 minutes while the CRM is open, and optional 99acres time after a rep's first check-in.")
    chain(f, [("Check in", ["location saved if allowed"], "work"), ("Day status", ["present, late, half day"], "work"),
              ("Check out", ["hours worked"], "work"), ("Monthly register", ["payroll CSV download"], "owner")], 10, 10, 220, 64, gap=50)
    f.box(10, 110, 220, 58, "Ask for leave", ["dates and reason"], "work")
    f.box(280, 110, 220, 58, "Manager approves", ["or rejects"], "owner")
    f.arrow([(230, 139), (278, 139)])
    f.arrow([(500, 139), (930, 139), (930, 76)], "shows in the register", 715, 132)
    f.box(10, 196, 220, 58, "CRM open in a browser", ["asks for location"], "neutral")
    f.box(280, 196, 260, 58, "Ping every 30 min", ["15, 30 or 60, or off"], "neutral")
    f.box(590, 196, 500, 58, "Owner sees last location and the day's trail", ["owner is never tracked; kept 90 days"], "owner")
    f.arrow([(230, 225), (278, 225)])
    f.arrow([(540, 225), (588, 225)])
    f.box(10, 276, 220, 58, "Rep's first check-in", ["of the day"], "work")
    f.box(280, 276, 260, 58, "99acres time", ["stopwatch + Open 99acres + steps; 5, 10 or 15 min"], "intake")
    f.box(590, 276, 220, 58, "CRM opens by itself", ["when the time is up"], "work")
    f.box(860, 276, 230, 58, "Owner sets it, off by default", ["managers and owner skip it"], "owner")
    f.arrow([(230, 305), (278, 305)])
    f.arrow([(540, 305), (588, 305)])
    return f.render()


def automations():
    f = Fig("au", 1100, 300, "Automations: a trigger starts a chain of up to 20 steps, which can include waits and AI steps.")
    f.text(10, 18, "WHEN THIS HAPPENS", "ch")
    trig = ["Lead created", "Form submitted", "Deal created", "Deal stage changed", "Task completed", "Contact updated", "Trial ending", "Payment failed"]
    for i, t in enumerate(trig):
        f.pill(10 + (i % 2) * 170, 32 + (i // 2) * 40, 160, t, "intake", h=30)
    f.box(380, 92, 200, 76, "Your automation", ["up to 20 steps,", "test run first"], "neutral", align="center")
    f.arrow([(340, 130), (378, 130)])
    f.arrow([(580, 130), (618, 130)])
    f.text(620, 18, "DO THESE STEPS", "ch")
    act = ["Send email", "Create task", "Assign rep", "Add tag", "Change status", "Notify someone", "Webhook", "Wait", "Log activity",
           "AI: hot / warm / cold", "AI: fill budget, size", "AI: draft a reply"]
    for i, t in enumerate(act):
        f.pill(620 + (i % 3) * 158, 32 + (i // 3) * 40, 150, t, "ai" if t.startswith("AI") else "work", h=30)
    f.text(10, 220, "Waits are picked up every minute. AI steps use your AI key, or simple rules without one, so a run never gets stuck.", "s")
    f.text(10, 240, "Every run is logged with each step's result.", "s")
    return f.render()


def ai():
    f = Fig("ai", 1100, 330, "The AI assistant uses your own key or works in basic mode. You talk to it (the default) or type. Voice shows results on the spot and saves new entries at once; important changes are asked first. Each time Voice opens is a new conversation, kept under History.")
    f.box(10, 10, 230, 58, "Your AI key", ["OpenAI, Anthropic, Gemini, OpenRouter"], "ai")
    f.box(10, 84, 230, 58, "Platform key", ["if you didn't add one"], "ai")
    f.box(10, 158, 230, 58, "Basic mode", ["rules only, no AI cost"], "neutral")
    f.arrow([(125, 68), (125, 82)], head=True)
    f.arrow([(125, 142), (125, 156)], head=True)
    f.box(300, 10, 230, 86, "You talk (Voice)", ["a sphere of dots listens in English,", "Hindi, Hinglish or Punjabi; a woman's", "voice answers; talk over it to cut in"], "work", align="center")
    f.box(300, 130, 230, 76, "Or you type (Text)", ["a small chat; every change", "is a card you approve"], "work", align="center")
    f.arrow([(240, 108), (270, 108), (270, 53), (298, 53)])
    f.arrow([(270, 108), (270, 168), (298, 168)])
    f.box(590, 10, 240, 58, "Asks for information", ["reads only what you may see"], "ai")
    f.box(890, 10, 200, 58, "Shown right there", ["table, one record, numbers, chart"], "sale")
    f.arrow([(530, 39), (588, 39)])
    f.arrow([(830, 39), (888, 39)])
    f.box(590, 92, 240, 58, "New entry or small edit", ["lead, client, deal, rent agreement, task,", "note, call, visit, leave or check-in"], "ai")
    f.box(890, 92, 200, 58, "Saved at once", ["shown with Undo, marked AI"], "sale")
    f.arrow([(530, 70), (560, 70), (560, 121), (588, 121)])
    f.arrow([(830, 121), (888, 121)])
    f.box(590, 174, 240, 58, "Important or unclear", ["flat hold or price, convert, deal won/lost,", "move a visit or leave, call, duplicates"], "warn")
    f.box(890, 174, 200, 58, "Asks first", ["say yes or no, or use the card"], "warn")
    f.arrow([(560, 121), (560, 203), (588, 203)])
    f.arrow([(830, 203), (888, 203)])
    f.box(590, 256, 240, 58, "Sends, deletes, many at once", ["WhatsApp, email, approving leave,", "or anything that can't be undone"], "warn")
    f.box(890, 256, 200, 58, "Needs a tap on Approve", ["a spoken yes is not enough"], "warn")
    f.arrow([(560, 203), (560, 285), (588, 285)])
    f.arrow([(830, 285), (888, 285)])
    f.box(10, 256, 520, 58, "Everything the AI creates or changes carries an AI mark", ["on leads, tasks and notes, and in the audit log, so people double-check it"], "neutral")
    return f.render()


def clock():
    f = Fig("ck", 1100, 120, "Jobs the CRM runs on its own, by how often.")
    items = [("Every minute", ["emails, automation waits, welcomes,", "call clocks, campaigns"]), ("Every 5 min", ["meeting reminders"]),
             ("Every 10 min", ["expired holds,", "billing checks"]), ("Every 15 min", ["99acres enquiries,", "first-call summaries"]),
             ("Every hour", ["scheduled reports,", "rent agreement reminders"]), ("3:30 at night", ["clean-up, old training", "workspaces"])]
    for i, (t, s) in enumerate(items):
        x = 10 + i * 182
        f.box(x, 20, 168, 76, t, s, "neutral", align="center")
    return f.render()


def billing():
    f = Fig("bi", 1100, 140, "A workspace moves from trial to paid; if a payment fails it gets a grace period, then is restricted, but data is never deleted.")
    chain(f, [("Free trial", ["3 days, everything on"], "neutral"), ("Active", ["paid plan"], "sale"),
              ("Past due", ["3-day grace, still works"], "warn"), ("Restricted", ["can log in, pay, export", "data never deleted"], "lost")],
          10, 20, 230, 70, gap=56)
    f.text(10, 125, "Plans: Starter ₹999 / month (2 users), Growth ₹2,499, Business ₹5,999, Enterprise on request. Coupons and proration supported.", "s")
    return f.render()


def routing():
    f = Fig("lr", 1100, 330, "Who gets a lead that arrives on its own: the owner picks automatic assignment (default) or review first; automatic assignment keeps a returning buyer with their rep, then the project's rep, then whoever has the fewest open leads.")
    f.box(10, 120, 190, 70, "Lead arrives on its own", ["99acres, website form,", "new WhatsApp chat"], "intake", align="center")
    f.box(250, 120, 170, 70, "Owner's setting", ["Settings, Lead assignment"], "owner", align="center")
    f.arrow([(200, 155), (248, 155)])
    f.box(470, 10, 240, 58, "Review first", ["portal leads wait in Awaiting review;", "others stay unassigned"], "warn")
    f.box(470, 120, 240, 70, "Automatic (default)", ["first rule that fits wins:"], "sale")
    f.arrow([(420, 140), (445, 140), (445, 39), (468, 39)], "review", 432, 92, anchor="end")
    f.arrow([(420, 155), (468, 155)], "auto", 444, 148)
    rules = [("1. Same buyer enquired before", "keep them with that rep"), ("2. Enquiry names a project", "give it to the project's rep"),
             ("3. Otherwise", "fewest open leads; tie: longest wait")]
    for i, (t, s2) in enumerate(rules):
        f.box(770, 10 + i * 66, 320, 56, t, [s2], "work")
        f.arrow([(710, 155), (740, 155), (740, 38 + i * 66), (768, 38 + i * 66)], head=True)
    f.box(770, 222, 320, 56, "Rep notified", ["first-call clock and welcome messages start"], "sale")
    f.arrow([(930, 198), (930, 220)])
    f.text(10, 238, "Who is in the rotation: the people the owner ticks; if nobody is ticked, all sales reps;", "s")
    f.text(10, 254, "with no reps, the managers; then the owner and admins. Anyone on approved leave today is skipped.", "s")
    f.text(10, 278, "An owner-built automation that assigns on Lead created runs first and wins.", "s")
    f.text(10, 302, "Leads added by hand go to the rep the person picks; CSV imports keep the owner from the file.", "s")
    return f.render()


def visibility():
    f = Fig("lv", 1100, 330, "Who sees which lead: the owner and admins see every lead; managers and sales reps see their own, their team's if the owner allows it, and the ones nobody has been given yet.")
    f.box(10, 120, 190, 70, "A lead", ["assigned to a rep,", "or not assigned yet"], "intake", align="center")
    f.box(250, 120, 190, 70, "Owner's setting", ["Settings, Lead visibility", "one choice for managers,", "one for sales reps"], "owner", align="center")
    f.arrow([(200, 155), (248, 155)])
    rows = [("Own and unassigned", "only their own leads, plus every unassigned lead", "sale"), ("Their team and unassigned", "own leads, their team's, plus unassigned", "work"),
            ("Every lead", "nothing is hidden", "neutral")]
    for i, (t, s2, c) in enumerate(rows):
        f.box(500, 10 + i * 66, 330, 56, t, [s2], c)
        f.arrow([(440, 155), (470, 155), (470, 38 + i * 66), (498, 38 + i * 66)], head=True)
    f.box(870, 10, 220, 56, "Default: sales reps", ["own and unassigned"], "sale")
    f.box(870, 76, 220, 56, "Default: managers", ["their team and unassigned"], "work")
    f.box(870, 142, 220, 56, "Always: owner and admins", ["every lead"], "owner")
    f.text(10, 238, "It is enforced on the server, so it holds on the Leads list, search, filters and export, the lead page and direct links,", "s")
    f.text(10, 254, "reports and the home screen, notes, tasks and files on a lead, WhatsApp, calls and the AI assistant.", "s")
    f.text(10, 278, "A team is the people who report to someone (Settings, Team) or share a team; a manager nobody reports to gets the people ranked below them.", "s")
    f.text(10, 302, "Reassigning a lead moves it at once. Contacts, companies and deals are not affected.", "s")
    return f.render()


def welcome():
    f = Fig("wm", 1100, 196, "Welcome messages: when the owner turns them on, qualifying new leads get one WhatsApp template and one email within about a minute, logged honestly.")
    chain(f, [("New lead", ["any source; CSV only", "if the owner allows"], "intake"),
              ("Does it qualify?", ["source, project, budget,", "not duplicate or do-not-contact"], "neutral"),
              ("Queued once", ["per channel, never", "sent twice"], "neutral"),
              ("Sent within a minute", ["WhatsApp: approved template", "Email: subject and body"], "work"),
              ("Logged", ["on the timeline and", "in Settings"], "owner")], 10, 20, 196, 80, gap=27)
    f.text(10, 140, "Off until the owner turns it on in Settings, Welcome messages. The message names the rep who was assigned.", "s")
    f.text(10, 160, "Leads in Awaiting review are held until someone accepts them. A failure (WhatsApp not connected, email not set up, Meta error) is", "s")
    f.text(10, 176, "shown as a failure, never as sent. A welcome doesn't count as the rep's first contact, so the first-call clock keeps running.", "s")
    return f.render()


def campaigns():
    f = Fig("cp", 1100, 354, "WhatsApp campaigns: the owner writes a template, Meta approves it, the owner picks who gets it, and the CRM sends it a little at a time within the daily limit and sending hours.")
    chain(f, [("Owner writes a template", ["in Campaigns, Templates;", "offer or update"], "owner"),
              ("Meta approves it", ["usually minutes;", "rejections say why"], "warn"),
              ("Pick who gets it", ["filters, people ticked by hand", "or an uploaded CSV / Excel list"], "intake"),
              ("Queued and sent", ["daily limit, sending hours,", "now or at a set time"], "work"),
              ("Report", ["sent, delivered, read,", "replied, failed"], "sale")], 10, 20, 196, 80, gap=27)
    f.box(10, 140, 330, 70, "Left out automatically", ["no phone, stopped offers, do-not-contact tags,", "had a campaign in the last few days, US numbers"], "neutral")
    f.box(390, 140, 330, 70, "Buyer replies", ["lands in the buyer's chat for their rep;", "STOP or Stop promotions marks them stopped"], "work")
    f.box(770, 140, 320, 70, "Pauses itself", ["WhatsApp disconnected, quality turns red,", "or 10 failures in a row; owner is told"], "lost")
    f.text(10, 246, "Only the owner can send campaigns. Each person on a lead or client has a WhatsApp offers setting: allowed, stopped, or not asked yet;", "s")
    f.text(10, 264, "reps can change it, and a buyer who sends STOP is marked stopped on their own. The cost estimate uses Meta's India price plus GST (18%, changeable).", "s")
    f.text(10, 282, "The same number is never messaged twice in one campaign, and two sending runs can never pick the same person.", "s")
    f.text(10, 300, "An Update template that reads like an offer, launch, greeting or push to book shows a warning that Meta may make it Marketing; it never blocks saving.", "s")
    f.text(10, 336, "Uploaded lists are checked first (bad rows, repeats); new numbers need a yes in the file or the owner's confirmation, and become clients tagged campaign upload at launch.", "s")
    f.text(10, 318, "The report keeps refreshing for 3 days as receipts arrive; Read counts only people with read receipts on, and no receipts after 10 minutes warns the webhook isn't set up.", "s")
    return f.render()


def first_call():
    f = Fig("fc", 1100, 290, "First-call speed: when a fresh lead reaches a rep, a 60-second clock starts; a call stops it, and late calls are flagged and the manager is told.")
    f.box(10, 20, 190, 70, "Lead gets a rep", ["arrives assigned, or", "someone assigns it"], "intake", align="center")
    f.box(250, 20, 190, 70, "Clock starts", ["60 seconds by default;", "office hours only"], "warn", align="center")
    f.box(490, 20, 190, 70, "Call now pop-up", ["for the rep"], "work", align="center")
    f.box(730, 20, 160, 70, "Called in time", ["time recorded"], "sale", align="center")
    f.arrow([(200, 55), (248, 55)])
    f.arrow([(440, 55), (488, 55)])
    f.arrow([(680, 55), (728, 55)], "call made", 704, 48)
    f.box(490, 130, 190, 70, "Too late", ["flag on the lead", "and in the leads list"], "lost", align="center")
    f.arrow([(585, 90), (585, 128)], "time runs out", 593, 113, anchor="start")
    f.box(730, 130, 360, 70, "Rep and their manager alerted", ["rep on leave: manager asked to hand it on;", "closing-time summary to managers"], "owner")
    f.arrow([(680, 165), (728, 165)])
    f.box(930, 20, 160, 70, "Report", ["on Home: average", "first-call time"], "owner", align="center")
    f.arrow([(890, 55), (928, 55)])
    f.text(10, 236, "Any outgoing call counts (through the company number or logged by hand, answered or not), as does a client's call someone picks up.", "s")
    f.text(10, 254, "No clock for leads someone adds for themselves, leads with no phone, already-contacted or closed leads, or leads older than 3 days.", "s")
    f.text(10, 272, "A lead after hours or on a holiday starts its clock when the office opens. The owner sets the time and alerts in Settings, First-call speed.", "s")
    return f.render()


def quiet_leads():
    f = Fig("ql", 1100, 250, "Quiet leads: on the day the owner picks, each rep gets a pop-up of their own leads that went quiet and marks the dead ones in one go.")
    f.box(10, 20, 200, 70, "Owner picks", ["quiet for 7 to 30 days,", "and a day of the week"], "owner", align="center")
    f.box(260, 20, 220, 70, "Check day arrives", ["rep opens the CRM;", "shown once that day"], "warn", align="center")
    f.box(530, 20, 250, 70, "Pop-up: your quiet leads", ["only leads assigned to that rep"], "work", align="center")
    f.box(830, 20, 260, 70, "Marked dead in bulk", ["status Lost,", "reason \u201cDead lead\u201d"], "lost", align="center")
    f.arrow([(210, 55), (258, 55)])
    f.arrow([(480, 55), (528, 55)])
    f.arrow([(780, 55), (828, 55)], "tick + mark", 804, 48)
    f.box(530, 130, 250, 56, "Not now", ["closes it until the next check day"], "neutral", align="center")
    f.arrow([(655, 90), (655, 128)])
    f.text(10, 214, "Quiet means: no answered call (unanswered attempts don't count), no site visit or meeting held or booked, and no note saying the client is interested, for the chosen days.", "s")
    f.text(10, 232, "Never listed: new enquiries nobody has contacted or called yet, closed leads, and other people's leads.", "s")
    return f.render()


def help_page():
    f = Fig("hp", 1100, 250, "Help: a guide organised by area, and a chat that answers how-to questions from that guide only, with or without an AI key.")
    f.box(10, 20, 200, 84, "Help page", ["Help menu, phone More sheet", "or search: 13 areas,", "60+ how-to articles"], "neutral")
    f.box(10, 130, 200, 70, "Search the guide", ["by area, or only what", "my role can do"], "neutral")
    f.arrow([(110, 104), (110, 128)])
    f.box(270, 60, 190, 76, "You ask", ["'flat ko hold kaise kare?'", "'who gets 99acres leads?'"], "work", align="center")
    f.arrow([(210, 62), (240, 62), (240, 98), (268, 98)])
    f.box(530, 10, 240, 70, "AI key and your role uses AI", ["AI writes the answer, only", "from the matching articles"], "ai")
    f.box(530, 116, 240, 70, "No key, viewer, or AI fails", ["the best matching article,", "steps shown as written"], "neutral")
    f.arrow([(460, 88), (495, 88), (495, 45), (528, 45)])
    f.arrow([(460, 108), (495, 108), (495, 151), (528, 151)])
    f.box(840, 60, 250, 76, "Answer + guide links", ["says when your role can't", "and who can; open the article"], "sale")
    f.arrow([(770, 45), (805, 45), (805, 88), (838, 88)])
    f.arrow([(770, 151), (805, 151), (805, 108), (838, 108)])
    f.text(10, 226, "The chat never sees or changes your leads, numbers or deals: the AI only gets the question and the guide.", "s")
    return f.render()


def training():
    f = Fig("tr", 1100, 470, "Training: a short tour for anyone new, tutorials the owner gives the team, and a training workspace with dummy data where they practise, gamified, with a timeline the owner can follow.")
    f.box(10, 20, 200, 70, "Someone new signs in", ["joined after training", "started (28 Oct 2026)"], "intake")
    f.box(270, 20, 220, 70, "Tour of the basics", ["6 to 8 steps, by role;", "skip, or replay from Help"], "neutral")
    f.arrow([(210, 45), (268, 45)], "others", 239, 38)
    f.box(270, 130, 220, 84, "Training workspace", ["their own practice copy:", "made-up leads, flats, tasks;", "opens by itself (or remind)"], "warn")
    f.arrow([(110, 90), (110, 172), (268, 172)], "rep the owner asked", 120, 165, anchor="start")
    f.box(550, 130, 240, 84, "Train there", ["tutorials: read, try it, 2-3", "questions; practice tasks", "ticked when really done"], "work")
    f.arrow([(490, 172), (548, 172)])
    f.box(550, 20, 240, 70, "Nothing leaves it", ["WhatsApp, calls, email are practice;", "real company data isn't in it"], "sale")
    f.arrow([(670, 128), (670, 92)], dashed=True)
    f.box(850, 130, 240, 84, "Finish training", ["training workspace and all", "its data deleted; back to", "the real CRM; celebration"], "sale")
    f.arrow([(790, 172), (848, 172)], "all done", 819, 165)
    f.box(850, 20, 240, 70, "Owner: Settings, Training", ["tutorials, practice tasks, roles;", "progress, points, Remind"], "owner")
    f.arrow([(970, 128), (970, 92)], dashed=True)
    f.box(270, 260, 220, 84, "Points and levels", ["50 per tutorial first try,", "task points, badges +10,", "finish +100; Rookie to Star"], "neutral")
    f.box(550, 260, 240, 84, "Badges and streak", ["First steps, Sharp mind,", "Hands-on, Perfect score,", "Quick learner, Graduate"], "neutral")
    f.box(850, 260, 240, 84, "Timeline", ["every step with time and", "points; the person and the", "owner (per person) see it"], "owner")
    f.arrow([(670, 216), (670, 258)], dashed=True)
    f.arrow([(380, 260), (380, 238), (600, 238), (600, 216)], dashed=True)
    f.arrow([(790, 302), (848, 302)], dashed=True)
    f.text(10, 380, "Leave any time and come back where you left off. A training workspace idle for 30 days, of someone who left, or after the owner turns it off", "s")
    f.text(10, 398, "is deleted by a nightly job; points, tutorials and the timeline are kept in the company's CRM.", "s")
    f.text(10, 422, "Anyone can take any tutorial from Help or Training. People already on the team are asked only if the owner turns on Existing team too.", "s")
    f.text(10, 440, "Help, profile and Training stay open while training is pending, and new-lead pop-ups still show. Only the owner can change training or see progress.", "s")
    return f.render()


def language():
    f = Fig("lg", 1100, 236, "Which language a person's screens are in: their own pick wins, then a pick made before signing in, then the owner's starting language, then English.")
    chain(f, [("Their own pick", ["account menu, Language,", "or Settings, Appearance & language"], "sale"),
              ("Picked before signing in", ["website or sign-in page;", "saved as their pick at sign-in"], "intake"),
              ("Owner's starting language", ["Settings, Appearance & language;", "never locks anyone"], "owner"),
              ("English", ["when nothing is set"], "neutral")], 10, 20, 245, 80, gap=33)
    f.text(10, 140, "English, Hindi, Hinglish (Hindi in English letters) and Punjabi (Gurmukhi). Saved on the account, so it follows the person to every phone and computer.", "s")
    f.text(10, 160, "Every screen, the Help guide, the tour and the tutorials change; names, notes and what people typed stay as written.", "s")
    f.text(10, 180, "Dates keep the day, month, year order with English digits, and amounts keep ₹ and Indian grouping (₹1,25,000).", "s")
    f.text(10, 204, "Emails and WhatsApp messages to clients are never translated: they go out exactly as written.", "s")
    return f.render()


def phone_app():
    f = Fig("pwa", 1100, 256, "Installing CRM Wala on a phone: open it in the browser, add it to the home screen, then it opens like an app and keeps itself up to date.")
    chain(f, [("Open the CRM on the phone", ["in Chrome (Android)", "or Safari (iPhone)"], "neutral"),
              ("Install it", ["Settings, Install the app:", "one button, or the iPhone steps"], "sale"),
              ("Opens from the home screen", ["full screen, no address bar;", "same sign-in as the website"], "intake"),
              ("New version deployed", ["a message says so;", "Refresh now switches over"], "owner")], 10, 20, 245, 80, gap=33)
    f.text(10, 140, "Kept on the phone: only the app's own code, styles and icons (the same for everyone) and a \"You're offline\" page. Old versions are removed on update.", "s")
    f.text(10, 160, "Never kept: leads, clients, phone numbers, photos, pages or anything from the server's data; those load fresh every time.", "s")
    f.text(10, 180, "No internet: a bar says you're offline inside the app, and opening a page shows the offline page instead of a browser error.", "s")
    f.text(10, 204, "Signing out clears what the phone was holding (the code cache and the compare lists), so the next person on a shared phone sees nothing.", "s")
    f.text(10, 228, "Push notifications on the phone are not part of this yet: reminders and lead alerts still show inside the open app.", "s")
    return f.render()
