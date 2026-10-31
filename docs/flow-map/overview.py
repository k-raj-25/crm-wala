from lib import UPDATED, Fig


def overview():
    f = Fig("ov", 1440, 1130, "The whole CRM on one page: enquiries come in, become leads, reps work them with calls, WhatsApp, email and flats, "
            "interested buyers become clients and deals, deals move through the pipeline to sold, while owners watch everything.")

    # ---- top band: owner's view --------------------------------------------------------------------------
    f.band(20, 16, 1400, 92, "Owner and managers see everything", "band band-owner")
    chips = [("Home dashboard (Team / Me)", 200), ("Reports + scheduled emails", 190), ("First-call speed report", 170),
             ("Audit log: who changed what", 200), ("Phone reveals logged", 160), ("Reminder pop-up log", 160),
             ("Attendance + live locations", 190)]
    x = 36
    for t, w in chips:
        f.pill(x, 56, w, t, "owner", h=30)
        x += w + 12

    # ---- step headers --------------------------------------------------------------------------------------
    f.step(20, 150, 1, "Enquiry comes in")
    f.step(300, 150, 2, "Lead is created")
    f.step(590, 150, 3, "Rep works the lead")
    f.step(1060, 150, 4, "Becomes a client")
    f.step(1250, 150, 5, "Deal pipeline")

    # ---- column 1: sources ---------------------------------------------------------------------------------
    f.box(20, 170, 220, 58, "99acres", ["login checked every 15 min"], "intake")
    f.box(20, 238, 220, 58, "NoBroker", ["enquiry emails, every 15 min"], "pending", dashed=True)
    srcs = [("Website form / Zapier", "your form link"), ("WhatsApp message", "from a new number"),
            ("Added by hand", "or pasted, photo, voice for AI"), ("CSV import", "map columns, check rows")]
    ys = [306, 374, 442, 510]
    for (t, s), y in zip(srcs, ys):
        f.box(20, y, 220, 58, t, [s], "intake")
        f.arrow([(240, y + 29), (270, y + 29)], head=False)
    f.arrow([(240, 267), (270, 267)], head=False, dashed=True)
    f.arrow([(270, 199), (270, 539)], head=False)
    f.arrow([(270, 355), (298, 355)])

    # ---- column 2: lead ------------------------------------------------------------------------------------
    f.box(300, 170, 240, 80, "Awaiting review", ["only if the owner chose", "'review portal leads first'"], "warn")
    f.arrow([(240, 199), (270, 199)], head=False)
    f.arrow([(270, 199), (298, 199)], dashed=True)
    f.arrow([(420, 250), (420, 298)], "owner accepts", 428, 279, anchor="start")
    f.box(300, 300, 240, 110, "New lead", ["name, phone, budget, size,", "preferred areas, project", "status: New enquiry"], "intake", tsize=15)
    f.box(300, 430, 240, 136, "Straight away", ["Scored 0 to 100, duplicates checked", "Rep picked: same buyer's rep, the",
                                                "project's rep, or fewest open leads", "Welcome WhatsApp + email (if on)",
                                                "60-second first-call clock starts", "Your own automations run"], "neutral")
    f.arrow([(420, 410), (420, 428)], head=False)

    # ---- column 3: working the lead -----------------------------------------------------------------------
    f.band(580, 160, 440, 530, None, "band band-work")
    f.arrow([(540, 355), (578, 355)], "assigned", 559, 345)
    f.pill(596, 176, 118, "New enquiry", "intake")
    f.pill(738, 176, 118, "Contacted", "work")
    f.pill(880, 176, 118, "Interested", "sale")
    f.arrow([(714, 189), (736, 189)])
    f.arrow([(856, 189), (878, 189)])
    f.text(800, 222, "can drop out as Not interested or Lost", "s", "middle")
    f.box(590, 238, 420, 60, "Do this next", ["one clear next step per lead: call now, reply, confirm visit…"], "work", tsize=14)
    tools = [("Call via company number", "client never sees rep's phone"), ("WhatsApp chat", "templates, brochures, replies"),
             ("Email from company inbox", "sent under rep's own name"), ("Site visit / meeting", "on the calendar"),
             ("Follow-ups + reminders", "pop-up with chime before it"), ("Matching flats + societies", "by budget, size, area"),
             ("Compare and share PDF", "flats or societies"), ("Society page link", "rep alerted when opened"),
             ("AI help", "draft reply, log visit by voice"), ("Hold a flat", "default 48 hours")]
    for i, (t, s) in enumerate(tools):
        col, row = i % 2, i // 2
        f.box(590 + col * 215, 312 + row * 68, 205, 58, t, [s], "work")
    f.text(596, 668, "Every call, message, email and visit", "s")
    f.text(596, 682, "lands on the lead's timeline", "s")

    # ---- column 4: convert ---------------------------------------------------------------------------------
    f.arrow([(1020, 355), (1058, 355)], "convert", 1039, 345)
    f.box(1060, 300, 160, 110, "Became a client", ["one click turns", "the lead into:"], "sale", align="center")
    f.box(1060, 430, 160, 46, "Client", ["history moves too"], "sale", align="center")
    f.box(1060, 486, 160, 46, "Builder", ["if a company is named"], "neutral", align="center")
    f.box(1060, 542, 160, 58, "Deal", ["on the chosen flat,", "priced from it"], "sale", align="center")
    f.arrow([(1140, 410), (1140, 428)], head=False)

    # ---- column 5: pipeline --------------------------------------------------------------------------------
    stages = [("Enquiry", "10%"), ("Site Visit", "30%"), ("Shortlisted", "50%"), ("Negotiation", "70%"), ("Token Paid", "90%")]
    for i, (s, p) in enumerate(stages):
        y = 170 + i * 56
        f.box(1270, y, 150, 44, f"{s}  ·  {p}", [], "stage", align="center")
        if i:
            f.arrow([(1345, y - 12), (1345, y - 2)])
    f.arrow([(1220, 571), (1240, 571), (1240, 192), (1268, 192)])
    f.box(1270, 470, 70, 56, "Lost", ["reason kept"], "lost", align="center")
    f.box(1350, 470, 70, 56, "Won", ["Closed"], "sale", align="center")
    f.arrow([(1385, 434), (1385, 468)])
    f.arrow([(1305, 434), (1305, 468)], dashed=True)
    f.text(1062, 626, "Drag deals between stages;", "s")
    f.text(1062, 641, "moves can run automations.", "s")
    f.text(1062, 656, "Lost can happen at any stage.", "s")

    # ---- bottom band: inventory ----------------------------------------------------------------------------
    f.band(20, 716, 1400, 154, "Projects and flats (your stock)", "band band-stock")
    f.box(40, 764, 230, 82, "Project / society", ["brochure, up to 10 photos, RERA,", "amenities, sizes, floor plans;", "or bulk upload from CSV / Excel"], "stock")
    f.box(300, 764, 120, 82, "Towers", ["floors can have", "different flat", "counts"], "stock", align="center")
    f.box(450, 764, 130, 82, "Flats", ["drawn as a tower", "colour = status"], "stock", align="center")
    f.arrow([(270, 805), (298, 805)])
    f.arrow([(420, 805), (448, 805)])
    f.box(640, 776, 120, 58, "For sale / rent", ["or vacant"], "stock", align="center")
    f.box(790, 776, 150, 58, "On hold", ["auto-released when", "the hold runs out"], "warn", align="center")
    f.box(1080, 776, 120, 58, "Booked", ["token paid"], "warn", align="center")
    f.box(1250, 776, 160, 58, "Sold / Rented", ["set when deal is won"], "sale", align="center")
    f.arrow([(760, 805), (788, 805)])
    f.arrow([(940, 805), (1078, 805)])
    f.arrow([(1200, 805), (1248, 805)])
    f.arrow([(865, 642), (865, 774)], "rep holds a flat", 873, 708, cls="a2", anchor="start")
    f.arrow([(1385, 526), (1385, 774)], "marks Sold", 1345, 690, cls="a2")
    f.arrow([(1305, 526), (1305, 752), (1140, 752), (1140, 774)], "frees the flat", 1222, 744, cls="a2", dashed=True)

    # ---- bottom: running everywhere -----------------------------------------------------------------------
    f.band(20, 892, 1400, 118, "Working across every step", "band")
    every = [("AI assistant", ["ask in plain words; it shows a card,", "you approve; works without a key"], "ai"),
             ("Automations", ["when X happens, do Y:", "email, task, assign, tag, wait"], "neutral"),
             ("Phone privacy", ["reps see masked numbers,", "calls and WhatsApp still work"], "owner"),
             ("Team and roles", ["Owner, Admin, Manager,", "Sales rep, Viewer"], "owner"),
             ("Background clock", ["reminders, holds, 99acres, welcomes,", "call clocks, campaigns, reports"], "neutral")]
    for i, (t, s, c) in enumerate(every):
        f.box(36 + i * 276, 932, 264, 62, t, s, c)

    # ---- account ------------------------------------------------------------------------------------------
    f.text(20, 1046, "YOUR ACCOUNT", "ch")
    acct = [("Sign up", "intake"), ("3-day free trial", "neutral"), ("Choose a plan, pay", "sale"), ("Full access", "sale")]
    x = 140
    for i, (t, c) in enumerate(acct):
        f.pill(x, 1028, 170, t, c, h=30)
        if i:
            f.arrow([(x - 28, 1043), (x - 2, 1043)])
        x += 200
    f.arrow([(910, 1043), (968, 1043)], "unpaid", 939, 1036)
    f.pill(970, 1028, 200, "3-day grace period", "warn", h=30)
    f.arrow([(1170, 1043), (1198, 1043)])
    f.pill(1200, 1028, 220, "Restricted: data kept, can pay", "lost", h=30)
    f.text(20, 1092, "Solid boxes are live in the app today. Dashed boxes are built but waiting to go live. "
           "Green arrows change a flat's status on their own.", "s")
    f.text(20, 1112, f"Drawn from the code on the main branch, last updated {UPDATED}.", "s")
    return f.render()
