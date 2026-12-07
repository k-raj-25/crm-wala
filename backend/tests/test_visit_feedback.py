import datetime as dt

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import VisitFeedback
from tests.conftest import signup
from tests.test_phone_privacy import _member


def _at(minutes: float) -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes)).isoformat()


def _visit(cl, lead_id, **over):
    body = {"title": "Site visit — Jasmine, A-801", "kind": "site_visit", "starts_at": _at(-90), "ends_at": _at(-45), "lead_id": lead_id, **over}
    r = cl.post("/api/v1/meetings", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _lead(cl, name="Jasmine"):
    return cl.post("/api/v1/leads", json={"first_name": name, "last_name": "Kaur"}).get_json()["data"]


def _feedback(cl, **q):
    r = cl.get("/api/v1/visit-feedback", query_string=q)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def test_marking_a_site_visit_done_makes_pending_feedback_and_a_task(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    lead = _lead(rep)
    v = _visit(rep, lead["id"])
    assert _feedback(rep)["data"] == []  # nothing until the visit is done
    assert rep.patch(f"/api/v1/meetings/{v['id']}", json={"status": "completed"}).status_code == 200
    rep.patch(f"/api/v1/meetings/{v['id']}", json={"summary": "went well"})  # saving again doesn't make a second one
    out = _feedback(rep)
    assert len(out["data"]) == 1 and out["meta"]["counts"]["feedback_pending"] == 1
    fb = out["data"][0]
    me = rep.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]
    assert fb["status"] == "pending" and fb["stage_label"] == "Feedback Pending"
    assert fb["meeting_id"] == v["id"] and fb["lead_id"] == lead["id"] and fb["rep_id"] == me and fb["visit"]["title"] == v["title"]
    tasks = rep.get("/api/v1/tasks", query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert [t["title"] for t in tasks] == [f"Collect client feedback: {v['title']}"] and tasks[0]["assignee_id"] == me
    # the visit itself carries the badge
    m = rep.get("/api/v1/meetings", query_string={"lead_id": lead["id"]}).get_json()["data"][0]
    assert m["feedback"]["stage"] == "feedback_pending" and m["feedback"]["id"] == fb["id"]


def test_ordinary_meetings_get_no_feedback(app):
    owner, _ = signup(app)
    m = _visit(owner, _lead(owner)["id"], kind="meeting", title="Office chat")
    owner.patch(f"/api/v1/meetings/{m['id']}", json={"status": "completed"})
    assert _feedback(owner)["data"] == []


def test_filling_in_the_survey_closes_the_task_and_books_the_follow_up(app):
    owner, _ = signup(app)
    lead = _lead(owner)
    v = _visit(owner, lead["id"])
    owner.patch(f"/api/v1/meetings/{v['id']}", json={"status": "completed"})
    fb = _feedback(owner)["data"][0]
    opts = owner.get("/api/v1/visit-feedback/options").get_json()["data"]
    assert len(opts["questions"]) >= 3 and opts["stages"]["follow_up_required"] == "Follow-up Required"
    # a rating is the one thing it can't go without
    assert owner.put(f"/api/v1/visit-feedback/{fb['id']}", json={"liked": "Balcony"}).status_code == 422
    photo = owner.post("/api/v1/files", data={"file": (__import__("io").BytesIO(b"\x89PNG fake"), "sign.png", "image/png"), "lead_id": lead["id"]},
                       content_type="multipart/form-data")
    assert photo.status_code == 201, photo.get_json()
    body = {"rating": 4, "property_rating": 5, "location_rating": 3, "liked": "Big balcony", "disliked": "Far from metro",
            "interest": "buy", "concerns": "Price a bit high", "next_action": "negotiate",
            "answers": [{"question": opts["questions"][0], "answer": "Loved it"}, {"question": opts["questions"][1], "answer": " "}],
            "confirmation_file_id": photo.get_json()["data"]["id"], "confirmation_kind": "signature",
            "follow_up_at": _at(60 * 24 * 2), "follow_up_note": "Share revised price"}
    r = owner.put(f"/api/v1/visit-feedback/{fb['id']}", json=body)
    assert r.status_code == 200, r.get_json()
    done = r.get_json()["data"]
    assert done["status"] == "completed" and done["stage"] == "follow_up_required" and done["rating"] == 4
    assert done["answers"] == [{"question": opts["questions"][0], "answer": "Loved it"}]  # blank answers dropped
    assert done["confirmation_kind"] == "signature" and done["completed_at"]
    tasks = {t["title"]: t for t in owner.get("/api/v1/tasks", query_string={"lead_id": lead["id"]}).get_json()["data"]}
    assert tasks[f"Collect client feedback: {v['title']}"]["status"] == "completed"
    fu = tasks["Follow up after site visit: Discuss price"]
    assert fu["kind"] == "follow_up" and fu["status"] == "todo" and fu["description"] == "Share revised price"
    # the follow-up done -> feedback completed
    owner.patch(f"/api/v1/tasks/{fu['id']}", json={"status": "completed"})
    assert _feedback(owner)["data"][0]["stage"] == "feedback_completed"
    # rescheduling later books a fresh follow-up
    r = owner.post(f"/api/v1/visit-feedback/{fb['id']}/follow-up", json={"follow_up_at": _at(60 * 24 * 7)})
    assert r.get_json()["data"]["stage"] == "follow_up_required"
    assert owner.post(f"/api/v1/visit-feedback/{fb['id']}/follow-up", json={"follow_up_at": _at(-60 * 24)}).status_code == 422
    # the lead's timeline has it
    tl = owner.get("/api/v1/timeline", query_string={"entity": "lead", "id": lead["id"]}).get_json()["data"]
    assert any(a["title"].startswith("Visit feedback:") for a in tl)


def test_pipeline_cards_show_the_feedback_stage(app):
    owner, _ = signup(app)
    lead = _lead(owner)
    deal = owner.post("/api/v1/deals", json={"name": "Jasmine — A-801", "value": 9000000}).get_json()["data"]
    v = _visit(owner, lead["id"], deal_id=deal["id"])
    owner.patch(f"/api/v1/meetings/{v['id']}", json={"status": "completed"})
    d = next(x for x in owner.get("/api/v1/deals").get_json()["data"] if x["id"] == deal["id"])
    assert d["visit_feedback"]["stage"] == "feedback_pending" and d["visit_feedback"]["label"] == "Feedback Pending"
    fb = _feedback(owner)["data"][0]
    owner.put(f"/api/v1/visit-feedback/{fb['id']}", json={"rating": 5, "interest": "buy", "next_action": "book"})
    d = next(x for x in owner.get("/api/v1/deals").get_json()["data"] if x["id"] == deal["id"])
    assert d["visit_feedback"]["stage"] == "feedback_completed"


def test_reps_get_gentle_reminders_until_it_is_filled_in(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    v = _visit(rep, _lead(rep)["id"])
    rep.patch(f"/api/v1/meetings/{v['id']}", json={"status": "completed"})
    fb_id = _feedback(rep)["data"][0]["id"]
    from app.services import visit_feedback as svc

    with app.app_context(), bypass_scope():
        assert svc.send_reminders()["sent"] == 0  # too soon after the visit
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)
        assert svc.send_reminders(later)["sent"] == 1
        assert svc.send_reminders(later + dt.timedelta(hours=1))["sent"] == 0  # not again within the day
        assert svc.send_reminders(later + dt.timedelta(hours=25))["sent"] == 1
        for i in range(2, 10):
            svc.send_reminders(later + dt.timedelta(hours=25 * i))
        assert len(db.session.get(VisitFeedback, fb_id).reminders) == svc.MAX_REMINDERS  # stops nagging
    notes = [n for n in rep.get("/api/v1/notifications").get_json()["data"] if n["title"] == "Client feedback still to fill in"]
    assert len(notes) == svc.MAX_REMINDERS and notes[0]["link"] == f"/app/visit-feedback?open={fb_id}"
    assert len(_feedback(rep)["data"][0]["reminders"]) == svc.MAX_REMINDERS  # shown as history
    rep.put(f"/api/v1/visit-feedback/{fb_id}", json={"rating": 3})
    with app.app_context(), bypass_scope():
        assert svc.send_reminders(later + dt.timedelta(days=30))["sent"] == 0  # done: no more


def test_question_checklist_is_shared_and_only_admins_change_it(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    assert rep.put("/api/v1/visit-feedback/questions", json={"questions": ["x"]}).status_code == 403
    r = owner.put("/api/v1/visit-feedback/questions", json={"questions": ["Is parking enough?", "  ", "Which floor do you prefer?"]})
    assert r.status_code == 200 and r.get_json()["data"]["questions"] == ["Is parking enough?", "Which floor do you prefer?"]
    assert rep.get("/api/v1/visit-feedback/options").get_json()["data"]["questions"] == ["Is parking enough?", "Which floor do you prefer?"]


def test_reps_only_see_feedback_on_leads_they_can_see(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    other = _member(app, owner, "sales_rep", "other@acme.io")
    owner.put("/api/v1/lead-visibility/settings", json={"rep": "own"})
    v = _visit(other, _lead(other, "Other")["id"])
    other.patch(f"/api/v1/meetings/{v['id']}", json={"status": "completed"})
    assert len(_feedback(other)["data"]) == 1
    assert len(_feedback(owner)["data"]) == 1
    fid = _feedback(other)["data"][0]["id"]
    assert rep.get("/api/v1/leads").get_json()["data"] == []  # the workspace hides others' leads from reps
    assert _feedback(rep)["data"] == []
    assert rep.put(f"/api/v1/visit-feedback/{fid}", json={"rating": 1}).status_code == 404


def test_a_clients_deal_shows_feedback_from_their_visit(app):
    owner, _ = signup(app)
    c = owner.post("/api/v1/contacts", json={"first_name": "Ravi", "last_name": "Shah"}).get_json()["data"]
    deal = owner.post("/api/v1/deals", json={"name": "Ravi — B-1203", "value": 7000000, "contact_id": c["id"]}).get_json()["data"]
    v = _visit(owner, None, contact_id=c["id"])
    owner.patch(f"/api/v1/meetings/{v['id']}", json={"status": "completed"})
    d = next(x for x in owner.get("/api/v1/deals").get_json()["data"] if x["id"] == deal["id"])
    assert d["visit_feedback"]["stage"] == "feedback_pending"
