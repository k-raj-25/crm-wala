"""Deterministic provider that answers from real CRM data using the same tools an LLM would call."""
from __future__ import annotations

import re

from flask import g

from app.services.ai import insights
from app.services.ai.providers import AIResult, ToolRunner, _collect_sources


def _money(v: float, cur: str = "INR") -> str:
    sym = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(cur, cur + " ")
    if cur == "INR":
        if v >= 1e7:
            return f"{sym}{v / 1e7:.2f} Cr"
        if v >= 1e5:
            return f"{sym}{v / 1e5:.2f} L"
    return f"{sym}{v:,.0f}"


def _days(q: str, default: int) -> int:
    m = re.search(r"(\d+)\s*(?:\+)?\s*days?", q)
    return int(m.group(1)) if m else default


# Basic mode only knows English questions. Spoken Hinglish (heard in English or Hindi letters) is turned into the English
# words it already understands, so "aaj kya karna hai" or "किन लीड्स से 3 दिन से बात नहीं हुई" get the same answer.
_HINGLISH = [
    (r"लीड्स|लीड", "leads"), (r"डील्स|डील", "deals"), (r"टास्क", "task"), (r"पाइपलाइन", "pipeline"), (r"टीम", "team"), (r"सेल्स", "sales"),
    (r"समरी|सारांश|saransh", "summarize"), (r"फ़ॉलो ?अप|फॉलो ?अप", "follow up"), (r"(\d+)\s*(?:din|दिन)\b", r"\1 days"),
    (r"\baaj\b.{0,20}\b(?:kya|kaam)\b|आज.{0,20}(?:क्या|काम)", "what should i focus on today"),
    (r"(?:baat|contact|call|sampark)\s+(?:nahi|nahin|na)\b|बात\s+नहीं|संपर्क\s+नहीं|कॉल\s+नहीं", "not contacted"),
    (r"close\s+(?:hone|hongi|honge|ho)\b|band\s+hone|क्लोज़?\s+होन", "likely to close"),
    (r"sabse\s+(?:badi|bade|bada)|सबसे\s+बड़", "biggest"),
    (r"(?:baaki|baki|pending|purane)\s+(?:kaam|task)|बाकी\s+(?:काम|task)|पेंडिंग", "overdue task"), (r"\bkaam\b|काम", "task"),
    (r"kam\s+(?:kyun|kyon|kyu)|(?:gir|ghat)\s+(?:kyun|kyon|kyu|raha|rahi)|कम\s+क्यों|गिर", "why pipeline declining"),
    (r"bikri|बिक्री|kamai|कमाई", "sales"), (r"sabse\s+(?:accha|achha|best)|सबसे\s+अच्छ", "who best"),
]


def english(q: str) -> str:
    """Basic mode's English reading of a Hinglish or Hindi question; English questions come back unchanged."""
    for pat, rep in _HINGLISH:
        q = re.sub(pat, rep, q, flags=re.I)
    return q


class MockProvider:
    name = "mock"

    # ---------------- content generation ----------------
    def complete(self, kind, system, prompt, context, images=None, max_tokens=900):
        if "fallback" in context and isinstance(context["fallback"], str):
            return AIResult(context["fallback"], model="rules-v1")
        if kind == "email_draft":
            return AIResult(self._email(context))
        if kind == "summary":
            return AIResult(self._summary(context))
        if kind == "meeting_summary":
            return AIResult(self._meeting(context))
        if kind == "ping":
            return AIResult("OK", model="rules-v1")
        return AIResult("")

    def json(self, kind, system, prompt, context, images=None, max_tokens=1500):
        """Every structured feature passes its deterministic answer as `fallback`; basic mode returns exactly that."""
        fb = context.get("fallback")
        return (dict(fb) if isinstance(fb, dict) else {}), AIResult("", model="rules-v1")

    def _email(self, c: dict) -> str:
        name = (c.get("name") or "there").split(" ")[0]
        goal, sender = c.get("goal") or "follow_up", c.get("sender") or "me"
        company = c.get("company")
        recent = c.get("recent_activity") or []
        last = recent[0]["title"] if recent else None
        openers = {
            "follow_up": f"I wanted to follow up on our recent conversation{f' about {company}' if company else ''}{f' ({last.lower()})' if last else ''}.",
            "intro": f"I'm {sender} — I came across {company or 'your work'} and thought there could be a good fit with what we do.",
            "proposal": "Thank you for your time so far. I've put together next steps for working together and wanted to make them easy to review.",
            "meeting": "I'd love to set up a short call to walk through how we can help.",
            "check_in": "Just checking in to see how things are going on your side.",
            "win_back": "It's been a little while since we last spoke, and I wanted to reconnect.",
        }
        asks = {
            "follow_up": "Would you be open to a quick 15-minute call this week to talk through next steps?",
            "intro": "Would a 15-minute intro call next week be worthwhile?",
            "proposal": "Could you let me know a good time to discuss, or if there's anything you'd like me to adjust?",
            "meeting": "Do you have 20 minutes on Thursday or Friday? Happy to work around your schedule.",
            "check_in": "If there's anything we can help with, just reply here — happy to jump on a call.",
            "win_back": "A lot has improved since we last spoke. Would you be open to a short catch-up?",
        }
        subjects = {"follow_up": f"Following up{f' — {company}' if company else ''}", "intro": f"Quick intro{f' for {company}' if company else ''}", "proposal": "Next steps",
                    "meeting": "Can we find 20 minutes?", "check_in": "Checking in", "win_back": "Let's reconnect"}
        body = f"Hi {name},\n\n{openers.get(goal, openers['follow_up'])}\n\n{asks.get(goal, asks['follow_up'])}\n\nBest regards,\n{sender}"
        return f"SUBJECT: {subjects.get(goal, 'Following up')}\n\n{body}"

    def _summary(self, c: dict) -> str:
        e = c.get("entity")
        lines = []
        if e == "deal":
            lines.append(f"**{c['name']}** is an open {_money(c['value'], c['currency'])} deal in **{c['stage']}** ({c['probability']}% likely)" + (f" with {c['company']}" if c.get("company") else "") + ".")
            if c.get("expected_close"):
                lines.append(f"Expected close: {c['expected_close']}.")
            if c.get("days_since_activity") is not None:
                lines.append(f"Last activity {c['days_since_activity']} day(s) ago." + (" ⚠️ This deal is going cold." if c["days_since_activity"] > 7 else ""))
        elif e == "lead":
            lines.append(f"**{c['name']}**{' at ' + c['company'] if c.get('company') else ''} is a *{c['status']}* lead with a score of **{c['score']}/100**" + (f" from {c['source'].replace('_', ' ')}" if c.get("source") else "") + ".")
            if c.get("score_reasons"):
                lines.append("Why this score: " + ", ".join(f"{r['label']} ({r['points']:+d})" for r in c["score_reasons"][:4]) + ".")
        elif e == "contact":
            lines.append(f"**{c['name']}**" + (f", {c['job_title']}" if c.get("job_title") else "") + (f" at {c['company']}" if c.get("company") else "") + ".")
            if c.get("deals"):
                lines.append("Deals: " + "; ".join(f"{d['name']} ({d['status']}, {_money(d['value'])})" for d in c["deals"][:4]) + ".")
        else:
            lines.append(f"**{c['name']}**" + (f" — {c['industry']}" if c.get("industry") else "") + ".")
            if c.get("deals"):
                won = sum(d["value"] for d in c["deals"] if d["status"] == "won")
                lines.append(f"{len(c['deals'])} deal(s); {_money(won)} won so far.")
        act = c.get("recent_activity") or []
        if act:
            lines.append("**Recent activity:** " + " → ".join(a["title"] for a in act[:4]))
        if c.get("notes"):
            lines.append("**Latest note:** " + c["notes"][0][:200])
        lines.append("**Suggested next step:** " + ("Schedule a follow-up within 2 days." if not act or (c.get("days_since_activity") or 0) > 7 else "Keep momentum — send a short recap and confirm the next meeting."))
        return "\n\n".join(lines)

    def _meeting(self, c: dict) -> str:
        notes = (c.get("notes") or "").strip()
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", notes) if s.strip()]
        actions = [s for s in sentences if re.search(r"\b(will|todo|to do|action|follow up|send|schedule|need to|next step)\b", s, re.I)]
        out = f"**Summary:** {' '.join(sentences[:3]) or 'No notes were captured for this meeting.'}"
        if actions:
            out += "\n\n**Action items:**\n" + "\n".join(f"- {a}" for a in actions[:6])
        return out

    # ---------------- assistant ----------------
    def chat(self, system: str, history: list[dict], tools: list[dict], run_tool: ToolRunner, max_steps: int = 5) -> AIResult:
        q = str(history[-1]["content"]).lower()
        sources: list[dict] = []

        def call(name, **kw):
            out = run_tool(name, kw)
            sources.extend(_collect_sources(out))
            return out

        def deals_md(rows, extra=lambda d: ""):
            return "\n".join(f"- **[{d['name']}]({d['url']})** — {_money(d['value'], d['currency'])} · {d['stage']} · {d['probability']}%{extra(d)}" for d in rows)

        text = ""
        page = getattr(g, "ai_page", None) or {}
        acted = self._act(q, page, run_tool)
        if acted is not None:
            return AIResult(acted, sources=sources[:8], model="rules-v1")
        q = english(q)
        if re.search(r"focus|today|what should i|priorit", q) and "lead" not in q:
            acts = insights.next_best_actions(6)
            from app.services import reporting

            f = reporting.todays_focus(g.workspace.id, g.user.id)
            head = f"**Today's focus:** {f['follow_ups']['count']} follow-ups · {f['meetings']['count']} meetings · {f['deals_attention']['count']} deals need attention · {f['overdue_tasks']['count']} overdue tasks."
            text = head + ("\n\n" + "\n".join(f"{i + 1}. **{a['title']}** — {a['reason']}" for i, a in enumerate(acts)) if acts else "\n\nNothing urgent. A great moment to prospect for new leads!")
            sources += [{"label": a["title"], "url": a["url"], "type": a["kind"]} for a in acts[:4]]
        elif re.search(r"(haven'?t|not|never|no).{0,20}(contact|touch|reach)|stale|going cold", q) and "deal" not in q:
            out = call("list_leads", stale_days=_days(q, 7), limit=10)
            ls = out.get("leads", [])
            text = (f"**{out.get('total', 0)} open leads** haven't been contacted in {_days(q, 7)}+ days. Here are the highest-scoring ones:\n\n" + "\n".join(
                f"- **[{l['name']}]({l['url']})**{' · ' + l['company'] if l['company'] else ''} — score {l['score']}, status {l['status']}" for l in ls)) if ls else f"Great news — every open lead has been contacted in the last {_days(q, 7)} days. 🎉"
        elif re.search(r"likely to close|close this month|closing|forecast", q):
            out = call("list_deals", status="open", closing="this_month", sort="probability", limit=8)
            ds = out.get("deals", [])
            text = (f"**{len(ds)} deals** are expected to close this month, worth **{_money(out['total_value'])}**. Ranked by likelihood × value:\n\n" + deals_md(ds)) if ds else "No open deals have an expected close date this month. Add close dates to your deals to get a forecast."
        elif re.search(r"highest|biggest|largest|top .*(deal|opportunit)|most valuable|high-value", q):
            out = call("list_deals", status="open", sort="value", limit=6)
            ds = out.get("deals", [])
            text = ("**Your highest-value open opportunities:**\n\n" + deals_md(ds)) if ds else "You have no open deals yet. Create one from a qualified lead."
        elif re.search(r"salesperson|sales rep|rep\b|team|who.*(best|highest|top)|conversion rate", q):
            out = call("team_performance", days=_days(q, 90))
            reps = out.get("reps", [])
            if reps:
                best = max(reps, key=lambda r: (r["win_rate"], r["revenue"]))
                text = f"Over the last {out['days']} days, **{best['rep']}** has the highest win rate at **{best['win_rate']}%** ({best['deals_won']} won, {_money(best['revenue'])} revenue).\n\n| Rep | Won | Lost | Win rate | Revenue |\n|---|---|---|---|---|\n" + "\n".join(
                    f"| {r['rep']} | {r['deals_won']} | {r['deals_lost']} | {r['win_rate']}% | {_money(r['revenue'])} |" for r in sorted(reps, key=lambda r: -r["win_rate"]))
            else:
                text = "I don't have enough closed deals yet to compare your team."
        elif re.search(r"declin|drop|down|why.*pipeline|pipeline.*(why|decreas)|slow", q):
            d = insights.pipeline_diagnosis(_days(q, 30))
            text = f"Your pipeline looks **{d['direction']}** compared with the previous {d['days']} days.\n\n" + "\n".join(f"- **{f['title']}** ({f['severity']}) — {f['detail']}" for f in d["findings"])
        elif re.search(r"summar", q):
            name = re.sub(r".*summari[sz]e\s+(?:this\s+|the\s+|my\s+)?(?:customer|deal|lead|contact|company)?\s*", "", q).strip(" ?.")
            hit = call("search_crm", query=name) if name and name not in ("this", "it") else {}
            first = next(((k, v[0]) for k, v in hit.items() if v), None)
            if first:
                ent = {"deals": "deal", "leads": "lead", "contacts": "contact", "companies": "company"}[first[0]]
                ctx = run_tool("record_context", {"entity": ent, "ident": first[1]["id"]})
                text = self._summary(ctx)
            else:
                text = "Tell me which customer, deal or lead to summarize — for example “Summarize Acme Corp”."
        elif re.search(r"email|write|draft", q):
            name = re.sub(r".*(?:for|to)\s+", "", q).strip(" ?.")
            hit = call("search_crm", query=name) if name else {}
            first = next(((k, v[0]) for k, v in hit.items() if v and k in ("leads", "contacts")), None)
            if first:
                ent = {"leads": "lead", "contacts": "contact"}[first[0]]
                ctx = run_tool("record_context", {"entity": ent, "ident": first[1]["id"]})
                text = "Here's a draft:\n\n```\n" + self._email({**ctx, "sender": g.user.name, "goal": "follow_up"}).replace("SUBJECT: ", "Subject: ") + "\n```"
            else:
                text = "Who is the email for? Try “Write a follow-up email for John Smith”."
        elif re.search(r"task|overdue|todo|to-do", q):
            view = "overdue" if "overdue" in q else "today"
            ts = call("list_tasks", view=view).get("tasks", [])
            text = (f"You have **{len(ts)} {view} task(s):**\n\n" + "\n".join(f"- {t['title']}" + (f" — due {t['due_at'][:10]}" if t["due_at"] else "") for t in ts)) if ts else f"You have no {view} tasks. ✅"
        elif re.search(r"pipeline|funnel|stage", q):
            out = call("pipeline_summary")
            text = f"Your open pipeline is **{_money(out['open_value'])}** across {out['open_deals']} deals ({_money(out['weighted_value'])} weighted).\n\n" + "\n".join(f"- {s['stage']}: {s['deals']} deals · {_money(s['value'])}" for s in out["stages"])
        elif re.search(r"revenue|sales|won|closed", q):
            out = call("revenue_trend", days=_days(q, 30))
            text = f"In the last {out['days']} days you closed **{out['deals_won']['value']} deals** for **{_money(out['revenue']['value'])}** (conversion {out['conversion_rate']['value']}%). You added {out['new_leads']['value']} new leads."
        else:
            hit = call("search_crm", query=q.strip(" ?."))
            if hit:
                text = "Here's what I found:\n\n" + "\n".join(f"**{k.title()}**\n" + "\n".join(f"- [{r['name']}]({r['url']})" for r in v) for k, v in hit.items())
            else:
                text = ("I can help with your CRM data. Try asking:\n\n- *What should I focus on today?*\n- *Which deals are most likely to close this month?*\n- *Which leads haven't been contacted in 7 days?*\n"
                        "- *Show me my highest-value opportunities.*\n- *Which salesperson has the highest conversion rate?*\n- *Why is my pipeline declining?*\n- *Summarize Acme Corp*")
        return AIResult(text, sources=sources[:8], model="rules-v1")

    MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
    HI_MONTHS = {"जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8, "सितंबर": 9, "अक्टूबर": 10, "नवंबर": 11, "दिसंबर": 12}

    def _dates(self, q: str) -> list:
        """Calendar days named in the request: 2026-11-23, 23/11, 23 Nov (2026), 23 नवंबर, tomorrow / kal."""
        import datetime as dt

        from app.services import attendance as att

        today = att.today(g.workspace)
        out = []
        for y, mo, d in re.findall(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", q):
            out.append(dt.date(int(y), int(mo), int(d)))
        for d, mo, y in re.findall(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d\d))?\b", q):
            out.append(dt.date(int(y or today.year), int(mo), int(d)))
        for d, name, y in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z\u0900-\u097f]+)\.?,?\s*(20\d\d)?", q):
            mo = self.MONTHS.get(name[:3]) if name.isascii() else self.HI_MONTHS.get(name)
            if mo:
                day = dt.date(int(y or today.year), mo, int(d))
                out.append(day if y or day >= today else day.replace(year=today.year + 1))
        if not out and re.search(r"\bday after tomorrow|\bparso|परसों", q):
            out.append(today + dt.timedelta(days=2))
        elif not out and re.search(r"\btomorrow|\bkal\b|कल", q):
            out.append(today + dt.timedelta(days=1))
        elif not out and re.search(r"\btoday|\baaj\b|आज", q):
            out.append(today)
        return out

    def _attendance(self, q: str, run_tool: ToolRunner) -> str | None:
        """Check in / out and leave in plain words (English, Hinglish or Hindi)."""
        if re.search(r"\bcheck(?:\s+me)?[\s-]?in\b|mark (?:my )?attendance|चेक[\s-]?इन|हाजिरी", q) and not re.search(r"leave|chhutti|छुट्टी", q):
            out = run_tool("propose_check_in", {"mode": "field" if re.search(r"\bsite\b|field", q) else "remote" if re.search(r"\bhome\b|remote|wfh", q) else "office"})
            return out.get("error") or "I've prepared your check-in for today. Check the card below and press Approve to save it."
        if re.search(r"\bcheck(?:\s+me)?[\s-]?out\b|चेक[\s-]?आउट", q):
            out = run_tool("propose_check_out", {})
            return out.get("error") or "I've prepared your check-out for today. Check the card below and press Approve to save it."
        if not re.search(r"\bleave\b|chhutti|chutti|छुट्टी|अवकाश", q):
            return None
        days = self._dates(q)
        if re.search(r"\bcancel|radd|रद्द|कैंसल", q):
            out = run_tool("propose_cancel_leave", {"date": days[0].isoformat()} if days else {})
            return out.get("error") or "I've prepared cancelling that leave. Check the card below and press Approve to save it."
        if not re.search(r"\bapply|\btake|\bneed|\bwant|\bput|\bmark|chahiye|lagao|laga do|kar do|अप्लाई|लगा|चाहिए|कर दो|दे दो", q):
            return None
        if not days:
            return "Which day should the leave be for? For example “Apply leave on 23 Nov”."
        kind = "sick" if re.search(r"\bsick|bimar|बीमार|medical", q) else "unpaid" if re.search(r"unpaid|without pay", q) else "casual"
        args = {"start_date": days[0].isoformat(), "end_date": max(days).isoformat(), "kind": kind, "half_day": bool(re.search(r"half|आधा|हाफ", q))}
        out = run_tool("propose_apply_leave", args)
        if out.get("error"):
            return out["error"]
        when = days[0].strftime("%d %b").lstrip("0") + (" to " + max(days).strftime("%d %b").lstrip("0") if max(days) != days[0] else "")
        return f"I've prepared your leave request for {when}. It goes to your manager to approve. Check the card below and press Approve to save it."

    def _act(self, q: str, page: dict, run_tool: ToolRunner) -> str | None:
        """Basic mode understands a few common requests; everything else needs the workspace's own AI key."""
        import datetime as dt

        from app.models.base import utcnow
        from app.services.ai import extract

        m = re.match(r"\s*(?:please\s+)?(?:remind me to|create (?:a )?task(?: to)?|add (?:a )?task(?: to)?)\s+(.+)", q)
        if m:
            title = m.group(1)
            for _ in range(3):  # "call Priya tomorrow at 11am" -> "call Priya"
                title = re.sub(r"\s+(?:at\s+)?(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)|today|tomorrow|kal|day after tomorrow|next week|(?:this |on |next )?(?:mon|tues|wednes|thurs|fri|satur|sun)day|in \d+ days?)\s*$", "", title, flags=re.I).strip(" .,")
            when = extract.follow_up_hint(q, utcnow()) or (utcnow() + dt.timedelta(hours=3) if "today" in q else utcnow().replace(hour=5, minute=30) + dt.timedelta(days=1))
            tm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", q, re.I)
            if tm:
                from app.services.ai.actions import _tz

                h = int(tm.group(1)) % 12 + (12 if tm.group(3).lower() == "pm" else 0)
                local = when.astimezone(_tz()).replace(hour=h, minute=int(tm.group(2) or 0))
                when = local.astimezone(dt.timezone.utc)
            if page.get("entity") == "lead" and page.get("id"):
                from app.extensions import db
                from app.models import Lead

                lead = db.session.get(Lead, page["id"]) if re.fullmatch(r"[0-9a-f-]{36}", str(page["id"])) else None
                if lead:
                    title = re.sub(r"\b(this lead|this client|them|him|her)\b", lead.name, title, flags=re.I)
            args = {"title": title[:1].upper() + title[1:], "due_at": when.isoformat()}
            if page.get("entity") in ("lead", "contact", "deal") and page.get("id"):
                args["record"] = {"type": page["entity"], "id": page["id"]}
            out = run_tool("propose_create_task", args)
            return out.get("error") or f"I've prepared a task **{args['title']}**. Check the card below and press **Approve** to save it."
        said = self._attendance(q, run_tool)
        if said is not None:
            return said
        m = re.search(r"\b(?:mark|move|set|change)\b.*?\b(?:as|to)\s+([a-z ]+?)\s*$", q)
        if m and page.get("entity") == "lead" and page.get("id"):
            out = run_tool("propose_update_lead", {"lead": page["id"], "changes": {"status": m.group(1).strip()}})
            return out.get("error") or "I've prepared that change. Review it below and press **Approve**."
        if re.match(r"\s*(please\s+)?(update|change|move|schedule|assign|give|mark|set|log|book|hold|convert|create|add|delete|reassign)\b", q):
            return ("I can prepare that change for you once your workspace connects its own AI key — an admin can do it in **Settings → AI assistant**. "
                    "Right now I'm in basic mode: I can answer questions about your leads, flats and deals, and create reminders (try “Remind me to call Priya tomorrow”).")
        return None
