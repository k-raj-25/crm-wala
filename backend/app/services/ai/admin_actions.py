""""Do it for me" for the rest of the CRM's set-up: deal pipelines and their stages, automations, importing rows the
person pastes into the chat, finding and merging duplicates, custom fields, teams and custom roles.

Same rules as actions.py: nothing is written here. Each tool returns a proposal of the screens' own API calls, run by
the browser as the signed-in person after Approve, so permissions, plan features, validation and the audit log apply
unchanged. Values that may hold {{...}} (automation steps, imported rows) travel as card values so the browser never
mistakes them for its own placeholders.
"""
from __future__ import annotations

import re

from flask import g

from app.extensions import db
from app.models import Automation, CustomFieldDef, Pipeline, PipelineStage, Role, Team
from app.services.ai.actions import ActionError, _add, _can, _need, _uuid, change, find_member, proposal

KINDS = {"open": "Open", "won": "Won", "lost": "Lost"}


def _diff(key, label, old, new):
    return change(key, label, None, None, input="readonly", display_from=old, display_to=f"{old if old not in (None, '') else 'None'} → {new}")


def _feature(key: str, what: str) -> None:
    if key not in (getattr(g, "features", None) or ()):
        raise ActionError(f"{what} isn't included in this company's plan.")


def _colour(v):
    from app.services.ai.settings_actions import _colour as c

    return c(v)


# ---- pipelines ------------------------------------------------------------------------------------------------------------

def _pipeline(ref) -> Pipeline:
    q = db.session.query(Pipeline).filter(Pipeline.workspace_id == g.workspace.id, Pipeline.deleted_at.is_(None))
    if not ref:
        p = q.filter(Pipeline.is_default.is_(True)).first()
        if p:
            return p
        raise ActionError("Which pipeline?")
    pid = _uuid(ref)
    p = q.filter(Pipeline.id == pid).first() if pid else (q.filter(Pipeline.name.ilike(str(ref).strip())).first()
                                                         or q.filter(Pipeline.name.ilike(f"%{str(ref).strip()}%")).first())
    if p is None:
        raise ActionError(f"There's no pipeline called “{ref}”. Pipelines: " + ", ".join(x.name for x in q.order_by(Pipeline.position)) + ".")
    return p


def _stage(p: Pipeline, ref) -> PipelineStage:
    s = str(ref or "").strip().lower()
    for st in p.stages:
        if s in (st.name.lower(), str(st.id)):
            return st
    for st in p.stages:
        if s and st.name.lower().startswith(s):
            return st
    raise ActionError(f"“{ref}” isn't a stage of {p.name}. Stages: " + ", ".join(st.name for st in p.stages) + ".")


def propose_manage_pipeline(action: str, pipeline: str | None = None, name: str | None = None, stage: str | None = None, probability: int | None = None,
                            kind: str | None = None, color: str | None = None, move_deals_to: str | None = None, order: list[str] | None = None,
                            position: int | None = None) -> dict:
    """Deal pipelines: add, rename, make_default or delete a pipeline; add_stage, edit_stage (name, probability, kind, colour), remove_stage
    or reorder_stages (the full order, or one stage and its new position)."""
    act = str(action or "").strip().lower().replace(" ", "_")
    base = "/api/v1/pipelines"
    if act in ("add", "create", "new"):
        _need("pipelines.create", "add pipelines")
        n = str(name or pipeline or "").strip()[:80]
        if not n:
            raise ActionError("What should the new pipeline be called?")
        return _add(proposal("add_pipeline", f"Add the pipeline {n}", url="/app/pipeline", changes=[change("name", "Pipeline", None, n)],
                             description="It starts with the usual stages (Enquiry to Closed and Lost), which you can change.",
                             ops=[{"method": "POST", "path": base, "body": {"name": "{{name}}"}}], undo=[{"method": "DELETE", "path": base + "/{{result.0.id}}"}]))
    p = _pipeline(pipeline)
    path = f"{base}/{p.id}"
    rec = {"type": "pipeline", "id": str(p.id), "name": p.name, "url": "/app/pipeline"}
    if act == "rename":
        _need("pipelines.update", "change pipelines")
        n = str(name or "").strip()[:80]
        if not n:
            raise ActionError("What's the new name?")
        return _add(proposal("update_pipeline", f"Rename the pipeline {p.name}", record=rec, changes=[change("name", "Name", p.name, n)],
                             ops=[{"method": "PATCH", "path": path, "body": {"name": "{{name}}"}}], undo=[{"method": "PATCH", "path": path, "body": {"name": p.name}}]))
    if act in ("make_default", "default"):
        _need("pipelines.update", "change pipelines")
        if p.is_default:
            raise ActionError(f"{p.name} is already the default pipeline.")
        old = db.session.query(Pipeline).filter(Pipeline.workspace_id == g.workspace.id, Pipeline.deleted_at.is_(None), Pipeline.is_default.is_(True)).first()
        return _add(proposal("update_pipeline", f"Make {p.name} the default pipeline", record=rec,
                             changes=[_diff("default", "Default pipeline", old.name if old else None, p.name)],
                             ops=[{"method": "PATCH", "path": path, "body": {"is_default": True}}],
                             undo=[{"method": "PATCH", "path": f"{base}/{old.id}", "body": {"is_default": True}}] if old else None))
    if act in ("delete", "remove"):
        _need("pipelines.delete", "delete pipelines")
        if p.is_default:
            raise ActionError(f"{p.name} is the default pipeline and can't be deleted. Make another one the default first.")
        return _add(proposal("delete_pipeline", f"Delete the pipeline {p.name}", record=rec, changes=[change("name", "Pipeline", None, p.name, input="readonly")],
                             warning="Its closed deals stay in reports. This can't be undone.", ops=[{"method": "DELETE", "path": path}]))
    _need("pipelines.update", "change pipelines")
    if act in ("reorder_stages", "reorder", "order_stages", "move_stage"):
        cur = sorted(p.stages, key=lambda x: x.position)
        if order:
            picked = [_stage(p, x) for x in order]
            if len({x.id for x in picked}) != len(picked):
                raise ActionError("Name each stage once.")
            rest = [x for x in cur if x.id not in {y.id for y in picked}]
            new = picked + rest
        elif stage and position:
            st = _stage(p, stage)
            new = [x for x in cur if x.id != st.id]
            new.insert(max(0, min(int(position) - 1, len(new))), st)
        else:
            raise ActionError("Give the stages in their new order (order), or a stage and its new position (1 = first).")
        if [x.id for x in new] == [x.id for x in cur]:
            raise ActionError("The stages are already in that order.")
        return _add(proposal("reorder_stages", f"Reorder the stages of {p.name}", record=rec, url="/app/pipeline",
                             changes=[_diff("order", "Stages", " → ".join(x.name for x in cur), " → ".join(x.name for x in new))],
                             ops=[{"method": "PUT", "path": path + "/stages/order", "body": {"ids": [str(x.id) for x in new]}}],
                             undo=[{"method": "PUT", "path": path + "/stages/order", "body": {"ids": [str(x.id) for x in cur]}}]))
    if act in ("add_stage", "new_stage"):
        n = str(name or stage or "").strip()[:60]
        if not n:
            raise ActionError("What should the new stage be called?")
        if any(st.name.lower() == n.lower() for st in p.stages):
            raise ActionError(f"{p.name} already has a stage called {n}.")
        k = str(kind or "open").strip().lower()
        if k not in KINDS:
            raise ActionError("A stage is open, won or lost.")
        body = {"name": "{{name}}", "kind": k, "probability": int(probability or 0)} | ({"color": _colour(color)} if color else {})
        return _add(proposal("add_stage", f"Add the stage {n} to {p.name}", record=rec, url="/app/pipeline",
                             changes=[change("name", "Stage", None, n), change("probability", "Chance of winning (%)", None, int(probability or 0), input="number")],
                             description="Open stages go before the closing ones; reorder on the Pipeline settings.",
                             ops=[{"method": "POST", "path": path + "/stages", "body": {**body, "probability": "{{probability}}"}}]))
    st = _stage(p, stage)
    spath = f"{path}/stages/{st.id}"
    if act in ("edit_stage", "rename_stage", "update_stage"):
        body, before, rows = {}, {}, []
        if name and name.strip() != st.name:
            body["name"], before["name"] = name.strip()[:60], st.name
            rows.append(_diff("name", "Name", st.name, body["name"]))
        if probability is not None and int(probability) != st.probability:
            if not 0 <= int(probability) <= 100:
                raise ActionError("The chance of winning is 0 to 100.")
            body["probability"], before["probability"] = int(probability), st.probability
            rows.append(_diff("probability", "Chance of winning (%)", st.probability, body["probability"]))
        if kind and kind.strip().lower() != st.kind:
            k = kind.strip().lower()
            if k not in KINDS:
                raise ActionError("A stage is open, won or lost.")
            body["kind"], before["kind"] = k, st.kind
            rows.append(_diff("kind", "Kind", KINDS[st.kind], KINDS[k]))
        if color:
            body["color"], before["color"] = _colour(color), st.color or "#6366f1"
            rows.append(_diff("color", "Colour", st.color, body["color"]))
        if not body:
            raise ActionError("Tell me what to change about the stage: name, chance of winning, kind or colour.")
        return _add(proposal("update_stage", f"Change the stage {st.name} ({p.name})", record=rec, changes=rows,
                             ops=[{"method": "PATCH", "path": spath, "body": body}], undo=[{"method": "PATCH", "path": spath, "body": before}]))
    if act in ("remove_stage", "delete_stage"):
        from sqlalchemy import func

        from app.models import Deal

        n = db.session.query(func.count(Deal.id)).filter(Deal.stage_id == st.id, Deal.deleted_at.is_(None)).scalar()
        q = ""
        rows = [change("stage", "Remove", None, f"{st.name} ({p.name})", input="readonly")]
        if n:
            if not move_deals_to:
                raise ActionError(f"{n} deal(s) are in {st.name}. Which stage should they move to?")
            to = _stage(p, move_deals_to)
            if to.id == st.id:
                raise ActionError("Pick a different stage to move the deals to.")
            q = f"?move_to={to.id}"
            rows.append(change("move", "Its deals move to", None, f"{to.name} ({n} deal{'s' if n != 1 else ''})", input="readonly"))
        return _add(proposal("remove_stage", f"Remove the stage {st.name} from {p.name}", record=rec, changes=rows, warning="This can't be undone.",
                             ops=[{"method": "DELETE", "path": spath + q}]))
    raise ActionError("For pipelines I can add, rename, make_default or delete a pipeline, and add_stage, edit_stage, remove_stage or reorder_stages.")


# ---- automations ----------------------------------------------------------------------------------------------------------

STEP_ALIASES = {"email": "send_email", "task": "create_task", "assign": "assign_user", "tag": "add_tag", "status": "change_status", "stage": "change_status",
                "notify": "send_notification", "notification": "send_notification", "wait": "delay", "activity": "create_activity", "note": "create_activity",
                "classify": "ai_classify_lead", "extract": "ai_extract_requirements", "draft_reply": "ai_draft_reply"}


def _steps(steps: list[dict]) -> tuple[list[dict], list[str]]:
    from app.services import automation as engine

    out, names = [], []
    for i, s in enumerate(steps or []):
        s = dict(s or {})
        at = str(s.pop("action", None) or s.pop("type", None) or "").strip().lower()
        at = STEP_ALIASES.get(at, at)
        if at not in engine.ACTIONS:
            raise ActionError(f"Step {i + 1}: “{at}” isn't a step I know. Steps: " + ", ".join(f"{k} ({v['label']})" for k, v in engine.ACTIONS.items() if k != "webhook") + ".")
        if at == "webhook":
            raise ActionError("Webhook steps need a web address checked on the Automations page; add that step there.")
        cfg = {}
        for f in engine.ACTIONS[at]["fields"]:
            v = s.get(f["key"], s.get("config", {}).get(f["key"]) if isinstance(s.get("config"), dict) else None)
            if v in (None, "") and "default" in f:
                v = f["default"]
            if f["type"] == "user" and v:
                v = str(find_member(v).id)
            if f["type"] == "number" and v not in (None, ""):
                try:
                    v = float(v)
                    v = int(v) if v == int(v) else v
                except (TypeError, ValueError) as e:
                    raise ActionError(f"Step {i + 1}: {f['label']} needs a number.") from e
            if f["type"] == "select" and v not in (None, "") and v not in f["options"]:
                raise ActionError(f"Step {i + 1}: {f['label']} must be one of: " + ", ".join(f["options"]) + ".")
            if v not in (None, ""):
                cfg[f["key"]] = v
        if at == "assign_user" and cfg.get("user_id"):
            cfg["strategy"] = "user"
        for key in {"send_email": ("subject", "body"), "create_task": ("title",), "add_tag": ("tag",), "change_status": ("value",),
                    "send_notification": ("title",), "create_activity": ("title",)}.get(at, ()):
            if not cfg.get(key):
                raise ActionError(f"Step {i + 1} ({engine.ACTIONS[at]['label']}) needs: {key.replace('_', ' ')}.")
        out.append({"id": f"a{i + 1}", "type": "action", "data": {"action_type": at, "config": cfg}, "position": {"x": 0, "y": (i + 1) * 150}})
        names.append(engine.ACTIONS[at]["label"] + (": " + ", ".join(f"{k} {v}" for k, v in cfg.items() if k != "strategy") if cfg else ""))
    if not out:
        raise ActionError("What should happen? Give at least one step, like create_task or send_email.")
    return out, names


def _build_automation(trigger: str, steps: list[dict], stage: str | None) -> tuple[str, dict, list[str], str]:
    """(trigger key, straight-line graph, step labels, "When" label) for an automation."""
    from app.services import automation as engine

    t = str(trigger or "").strip().lower().replace(" ", "_")
    t = {"lead_created": "lead.created", "new_lead": "lead.created", "deal_created": "deal.created", "new_deal": "deal.created", "stage_changed": "deal.stage_changed",
         "deal_stage_changed": "deal.stage_changed", "task_completed": "task.completed", "task_done": "task.completed", "contact_updated": "contact.updated",
         "form_submitted": "form.submitted"}.get(t, t)
    if t not in engine.TRIGGERS or t in ("trial.ending", "payment.failed"):
        raise ActionError("Start it when: lead.created, deal.created, deal.stage_changed, task.completed, contact.updated or form.submitted.")
    nodes, names = _steps(steps)
    graph = {"nodes": [{"id": "trigger", "type": "trigger", "data": {"trigger_type": t, "config": {"stage": stage} if stage else {}}, "position": {"x": 0, "y": 0}}, *nodes],
             "edges": [{"id": f"e{i}", "source": a["id"], "target": b["id"]} for i, (a, b) in
                       enumerate(zip([{"id": "trigger"}, *nodes], nodes))]}
    return t, graph, names, engine.TRIGGERS[t]["label"] + (f" (to {stage})" if stage else "")


def propose_create_automation(name: str, trigger: str, steps: list[dict], stage: str | None = None, active: bool = True) -> dict:
    """An automation: when <trigger> happens, do these steps in order."""
    _feature("automation_builder", "Automations")
    _need("automations.create", "create automations")
    from app.services import automation as engine

    t, graph, names, when = _build_automation(trigger, steps, stage)
    n = str(name or "").strip()[:160] or engine.TRIGGERS[t]["label"]
    rows = [change("name", "Name", None, n), change("trigger", "When", None, when, input="readonly"),
            change("graph", "Then", None, graph, input="readonly", display_to=" → ".join(names)),
            change("active", "Turned on", None, "Yes" if active else "No, saved off", input="readonly")]
    body = {"name": "{{name}}", "trigger_type": t, "trigger_config": {"stage": stage} if stage else {}, "graph": "{{graph}}", "is_active": bool(active)}
    return _add(proposal("create_automation", f"Add the automation {n}", changes=rows, url="/app/automations",
                         description="It runs by itself from now on" + (" (it's saved turned off)." if not active else ". Turn it off any time on the Automations page."),
                         ops=[{"method": "POST", "path": "/api/v1/automations", "body": body}],
                         undo=[{"method": "DELETE", "path": "/api/v1/automations/{{result.0.id}}"}]))


def _step_label(node: dict) -> str:
    from app.services import automation as engine

    at = (node.get("data") or {}).get("action_type") or node.get("type") or "step"
    return (engine.ACTIONS.get(at) or {}).get("label") or str(at).replace("_", " ")


def _automation(ref) -> Automation:
    q = db.session.query(Automation).filter(Automation.workspace_id == g.workspace.id, Automation.deleted_at.is_(None))
    aid = _uuid(ref)
    a = q.filter(Automation.id == aid).first() if aid else (q.filter(Automation.name.ilike(str(ref or "").strip())).first()
                                                           or q.filter(Automation.name.ilike(f"%{str(ref or '').strip()}%")).first())
    if a is None:
        raise ActionError(f"There's no automation called “{ref}”. Use list_automations to see them.")
    return a


def propose_update_automation(automation: str, action: str, name: str | None = None, steps: list[dict] | None = None, trigger: str | None = None,
                              stage: str | None = None) -> dict:
    """Turn an automation on or off, rename it, delete it, test it (a dry run) or replace its steps (and trigger)."""
    _feature("automation_builder", "Automations")
    a = _automation(automation)
    path = f"/api/v1/automations/{a.id}"
    act = str(action or "").strip().lower()
    rec = {"type": "automation", "id": str(a.id), "name": a.name, "url": f"/app/automations/{a.id}"}
    if act in ("on", "turn_on", "enable", "start", "activate", "off", "turn_off", "disable", "stop", "pause", "deactivate"):
        _need("automations.update", "change automations")
        on = act in ("on", "turn_on", "enable", "start", "activate")
        if a.is_active == on:
            raise ActionError(f"{a.name} is already {'on' if on else 'off'}.")
        return _add(proposal("update_automation", f"Turn {'on' if on else 'off'} the automation {a.name}", record=rec,
                             changes=[_diff("active", "Running", "On" if a.is_active else "Off", "On" if on else "Off")],
                             ops=[{"method": "PATCH", "path": path, "body": {"is_active": on}}], undo=[{"method": "PATCH", "path": path, "body": {"is_active": a.is_active}}]))
    if act == "rename":
        _need("automations.update", "change automations")
        if not name:
            raise ActionError("What's the new name?")
        return _add(proposal("update_automation", f"Rename the automation {a.name}", record=rec, changes=[change("name", "Name", a.name, name.strip()[:160])],
                             ops=[{"method": "PATCH", "path": path, "body": {"name": "{{name}}"}}], undo=[{"method": "PATCH", "path": path, "body": {"name": a.name}}]))
    if act in ("delete", "remove"):
        _need("automations.delete", "delete automations")
        return _add(proposal("delete_automation", f"Delete the automation {a.name}", record=rec, warning="It stops running and is removed. This can't be undone.",
                             changes=[change("name", "Automation", None, a.name, input="readonly")], ops=[{"method": "DELETE", "path": path}]))
    if act in ("steps", "replace_steps", "edit_steps", "change_steps", "edit"):
        _need("automations.update", "change automations")
        import json

        st = stage if stage is not None else (a.trigger_config or {}).get("stage")
        t, graph, names, when = _build_automation(trigger or a.trigger_type, steps or [], st)
        shown = " → ".join(names)
        old_steps = " → ".join(_step_label(n) for n in (a.graph or {}).get("nodes", []) if n.get("type") not in ("trigger",)) or "None"
        body = {"graph": "{{graph}}", "trigger_type": t, "trigger_config": {"stage": st} if st else {}}
        # Undo puts the old steps back, unless they hold {{fields}} (an email's {{first_name}}) that the undo would blank out.
        safe = '"{{' not in json.dumps(a.graph or {})
        return _add(proposal("update_automation", f"Change the steps of {a.name}", record=rec, url=f"/app/automations/{a.id}",
                             changes=[change("trigger", "When", None, when, input="readonly"), _diff("steps", "Steps", old_steps, shown),
                                      change("graph", "New steps", None, graph, input="readonly", display_to=shown)],
                             description="Only straight-line steps can be made here; branches (if/else) are built on the Automations page.",
                             ops=[{"method": "PATCH", "path": path, "body": body}],
                             undo=[{"method": "PATCH", "path": path, "body": {"graph": a.graph, "trigger_type": a.trigger_type, "trigger_config": a.trigger_config or {}}}] if safe else None))
    if act in ("test", "dry_run", "try"):
        _need("automations.update", "test automations")
        return _add(proposal("test_automation", f"Test the automation {a.name}", record=rec, url=f"/app/automations/{a.id}",
                             changes=[change("name", "Automation", None, a.name, input="readonly")],
                             description="A dry run: it walks through the steps and shows what would happen, without sending or changing anything.",
                             ops=[{"method": "POST", "path": path + "/test", "body": {}}], extra={"open_result": f"/app/automations/{a.id}", "open_label": "Open the automation"}))
    raise ActionError("For an automation I can turn it on or off, rename it, delete it, test it, or replace its steps (action steps). Branches are built on the Automations page.")


def list_automations() -> dict:
    if "automation_builder" not in (getattr(g, "features", None) or ()):
        return {"error": "Automations aren't included in this company's plan."}
    if not _can("automations.read"):
        return {"error": "Your role doesn't allow you to see automations."}
    from app.services import automation as engine

    rows = db.session.query(Automation).filter(Automation.workspace_id == g.workspace.id, Automation.deleted_at.is_(None)).order_by(Automation.created_at.desc()).limit(40).all()
    return {"automations": [{"name": a.name, "on": a.is_active, "when": engine.TRIGGERS.get(a.trigger_type, {}).get("label", a.trigger_type),
                             "steps": [engine.ACTIONS.get(n["data"].get("action_type"), {}).get("label") for n in (a.graph or {}).get("nodes", []) if n.get("type") == "action"],
                             "runs": a.run_count, "url": f"/app/automations/{a.id}"} for a in rows]}


# ---- import from pasted rows --------------------------------------------------------------------------------------------

IMPORT_ENTITIES = {"lead": "leads", "leads": "leads", "client": "leads", "clients": "leads", "contact": "contacts", "contacts": "contacts",
                   "company": "companies", "companies": "companies", "deal": "deals", "deals": "deals", "project": "projects", "projects": "projects"}
MAX_CHAT_ROWS = 500


def propose_import(entity: str, text: str, skip_duplicates: bool = True) -> dict:
    """Import rows the user pasted into the chat (CSV, tab-separated from Excel, or one per line with commas)."""
    from app.api.v1.data import ENTITY_PERM
    from app.services import importer

    _need("data.import", "import data")
    e = IMPORT_ENTITIES.get(str(entity or "").strip().lower())
    if not e:
        raise ActionError("Import leads, clients, companies, deals or projects?")
    _need(ENTITY_PERM[e], f"add {e}")
    raw = str(text or "").strip()
    if not raw:
        raise ActionError("Paste the rows (with a header line like Name, Phone, Email) and I'll import them. For a file, use Settings > Import.")
    if "\t" in raw.splitlines()[0]:
        raw = "\n".join(",".join('"' + c.replace('"', '""') + '"' for c in line.split("\t")) for line in raw.splitlines())
    headers, data = importer.parse_csv(raw.encode())
    rows = [dict(zip(headers, r)) for r in data]
    if not rows:
        raise ActionError("I need a header line and at least one row under it.")
    if len(rows) > MAX_CHAT_ROWS:
        raise ActionError(f"That's {len(rows)} rows; from the chat I import up to {MAX_CHAT_ROWS}. For more, use Settings > Import with the file.")
    mapping = importer.suggest_mapping(e, headers)
    if not any(k in mapping for k in ("first_name", "full_name", "name")):
        raise ActionError("I couldn't find a name column. Add a header like Name or First name.")
    v = importer.validate_rows(e, mapping, rows)
    bad = [x for x in v["errors"] if x.get("severity") != "warning"]
    dups = [x for x in v["errors"] if x.get("severity") == "warning"]
    labels = {f["key"]: f["label"] for f in importer.fields_for(e)}
    out_rows = [change("entity", "Import", None, f"{len(rows)} {e}", input="readonly"),
                change("mapping", "Columns", None, None, input="readonly", display_to=", ".join(f"{h} → {labels.get(k, k)}" for k, h in mapping.items())),
                change("rows", "Rows", None, rows, input="readonly", display_to="; ".join(", ".join(str(x) for x in r.values() if x) for r in rows[:3]) + (" …" if len(rows) > 3 else "")),
                change("check", "Check", None, f"{v['valid']} ready" + (f", {len(bad)} problem(s) (those rows are skipped)" if bad else "")
                       + (f", {len(dups)} already in the CRM" + (" (skipped)" if skip_duplicates else "") if dups else ""), input="readonly")]
    if bad:
        out_rows.append(change("problems", "Problems", None, "; ".join(f"row {x['row'] + 1} {x['field']}: {x['message']}" for x in bad[:5]), input="readonly"))
    unmapped = [h for h in headers if h not in mapping.values()]
    if unmapped:
        out_rows.append(change("unmapped", "Not imported", None, ", ".join(unmapped), input="readonly"))
    return _add(proposal("import_rows", f"Import {len(rows)} {e}", changes=out_rows, url="/app/settings/data",
                         warning="An import can't be undone in one go." if len(rows) > 1 else None,
                         description="Imported the same way as Settings > Import; the import shows in its history.",
                         ops=[{"method": "POST", "path": "/api/v1/import/commit", "body": {"entity_type": e, "mapping": mapping, "rows": "{{rows}}",
                                                                                        "skip_duplicates": bool(skip_duplicates), "filename": "Pasted in the AI assistant"}}]))


# ---- duplicates ------------------------------------------------------------------------------------------------------------

def find_duplicates(entity: str = "lead") -> dict:
    from app.api.v1.data import find_duplicate_groups

    e = "contact" if str(entity).lower().startswith(("contact", "flat", "owner")) else "lead"
    if not _can(f"{e}s.read"):
        return {"error": f"Your role doesn't allow you to see {e}s."}
    groups = find_duplicate_groups(e)[:20]
    return {"entity": e, "groups": [{"reason": gr["reason"], "records": [{"id": r["id"], "name": r["name"], "email": r["email"], "phone": r["phone"],
                                                                          "status": r.get("status"), "created": r["created_at"][:10]} for r in gr["records"]]} for gr in groups],
            "count": len(groups), "url": "/app/settings/data"}


def _dup_records(e: str, ids: list[str]):
    from app.api.v1.data import DUP_MODELS, _q

    model = DUP_MODELS[e]
    uids = [_uuid(x) for x in ids]
    if not all(uids):
        raise ActionError("Give the record ids from find_duplicates.")
    rows = _q(model).filter(model.id.in_(uids), model.workspace_id == g.workspace.id, model.deleted_at.is_(None)).all()
    if len(rows) != len(set(uids)):
        raise ActionError("Some of those records don't exist any more, or you can't see them.")
    return {str(r.id): r for r in rows}


def propose_merge_duplicates(entity: str, keep: str, merge: list[str]) -> dict:
    """Merge duplicate leads or clients into the one to keep (its blanks are filled from the others; their history moves over)."""
    e = "contact" if str(entity).lower().startswith(("contact", "flat", "owner")) else "lead"
    _need("contacts.update", "merge records")
    _need(f"{e}s.delete", f"merge {e}s")
    merge = [m for m in (merge or []) if m != keep]
    if not merge:
        raise ActionError("Which records should be merged into the one you keep?")
    recs = _dup_records(e, [keep, *merge])
    k = recs[str(_uuid(keep))]
    rows = [change("keep", "Keep", None, f"{k.name} ({k.email or k.phone and 'phone on file' or 'no contact'})", input="readonly"),
            change("merge", "Merge into it", None, ", ".join(recs[str(_uuid(m))].name for m in merge), input="readonly")]
    return _add(proposal("merge_duplicates", f"Merge {len(merge)} duplicate {e}{'s' if len(merge) > 1 else ''} into {k.name}", changes=rows,
                         record={"type": e, "id": str(k.id), "name": k.name}, warning="The others are removed and their notes, tasks, calls and visits move over. This can't be undone.",
                         ops=[{"method": "POST", "path": "/api/v1/duplicates/merge", "body": {"entity_type": e, "primary_id": str(k.id), "merge_ids": [str(_uuid(m)) for m in merge]}}]))


def propose_ignore_duplicates(entity: str, records: list[str]) -> dict:
    """Mark records as not duplicates, so they stop being suggested."""
    e = "contact" if str(entity).lower().startswith(("contact", "flat", "owner")) else "lead"
    _need("contacts.update", "change records")
    recs = _dup_records(e, records or [])
    if len(recs) < 2:
        raise ActionError("Give at least two records.")
    return _add(proposal("ignore_duplicates", "Mark these as not duplicates", changes=[change("records", "Records", None, ", ".join(r.name for r in recs.values()), input="readonly")],
                         ops=[{"method": "POST", "path": "/api/v1/duplicates/ignore", "body": {"entity_type": e, "ids": list(recs)}}]))


# ---- custom fields ---------------------------------------------------------------------------------------------------------

FIELD_TYPES = ["text", "number", "currency", "date", "dropdown", "multi_select", "checkbox", "url", "email", "phone"]
FIELD_ON = {"lead": "lead", "leads": "lead", "client": "lead", "clients": "lead", "contact": "contact", "company": "company", "deal": "deal", "project": "project"}


def propose_manage_custom_field(action: str, label: str, on: str = "lead", field_type: str = "text", options: list[str] | None = None, new_label: str | None = None,
                                required: bool | None = None) -> dict:
    """Add, rename (or change options) or delete a custom field on leads, contacts (flat owners), companies, deals or projects."""
    _feature("custom_fields", "Custom fields")
    _need("settings.manage", "change custom fields")
    ent = FIELD_ON.get(str(on or "lead").strip().lower())
    if not ent:
        raise ActionError("Custom fields go on leads, clients, companies, deals or projects.")
    act = str(action or "").strip().lower()
    q = db.session.query(CustomFieldDef).filter(CustomFieldDef.workspace_id == g.workspace.id, CustomFieldDef.entity_type == ent)
    if act in ("add", "create", "new"):
        ft = str(field_type or "text").strip().lower().replace(" ", "_").replace("multiselect", "multi_select")
        ft = {"list": "dropdown", "choice": "dropdown", "money": "currency", "amount": "currency", "yes/no": "checkbox", "link": "url"}.get(ft, ft)
        if ft not in FIELD_TYPES:
            raise ActionError("Field types: " + ", ".join(FIELD_TYPES) + ".")
        opts = [str(o).strip()[:100] for o in options or [] if str(o).strip()]
        if ft in ("dropdown", "multi_select") and not opts:
            raise ActionError("What are the choices for this list?")
        lab = str(label or "").strip()[:100]
        if not lab:
            raise ActionError("What should the field be called?")
        if q.filter(CustomFieldDef.label.ilike(lab)).first():
            raise ActionError(f"There's already a field called {lab} on {ent}s.")
        rows = [change("label", "Field", None, lab), change("type", "Type", None, ft.replace("_", " "), input="readonly"), change("on", "On", None, f"{ent}s", input="readonly")]
        if opts:
            rows.append(change("options", "Choices", None, ", ".join(opts), input="readonly"))
        return _add(proposal("add_custom_field", f"Add the field {lab} to {ent}s", changes=rows, url="/app/settings/custom-fields",
                             ops=[{"method": "POST", "path": "/api/v1/custom-fields", "body": {"entity_type": ent, "label": "{{label}}", "field_type": ft, "options": opts,
                                                                                            "required": bool(required)}}],
                             undo=[{"method": "DELETE", "path": "/api/v1/custom-fields/{{result.0.id}}"}]))
    f = q.filter(CustomFieldDef.label.ilike(str(label or "").strip())).first() or q.filter(CustomFieldDef.label.ilike(f"%{str(label or '').strip()}%")).first()
    if f is None:
        raise ActionError(f"There's no custom field “{label}” on {ent}s. Fields: " + (", ".join(x.label for x in q.order_by(CustomFieldDef.position)) or "none") + ".")
    path = f"/api/v1/custom-fields/{f.id}"
    if act in ("delete", "remove"):
        return _add(proposal("delete_custom_field", f"Delete the field {f.label} from {ent}s", changes=[change("label", "Field", None, f.label, input="readonly")],
                             warning="It stops showing on every record. Values already filled in are kept but hidden. This can't be undone.",
                             url="/app/settings/custom-fields", ops=[{"method": "DELETE", "path": path}]))
    body, before, rows = {}, {}, []
    if new_label and new_label.strip() != f.label:
        body["label"], before["label"] = new_label.strip()[:100], f.label
        rows.append(_diff("label", "Name", f.label, body["label"]))
    if options is not None:
        body["options"], before["options"] = [str(o).strip()[:100] for o in options if str(o).strip()], list(f.options or [])
        rows.append(_diff("options", "Choices", ", ".join(f.options or []), ", ".join(body["options"])))
    if required is not None and bool(required) != f.required:
        body["required"], before["required"] = bool(required), f.required
        rows.append(_diff("required", "Required", "Yes" if f.required else "No", "Yes" if required else "No"))
    if not body:
        raise ActionError("Tell me the new name, choices, or whether it's required.")
    return _add(proposal("update_custom_field", f"Change the field {f.label}", changes=rows, url="/app/settings/custom-fields",
                         ops=[{"method": "PATCH", "path": path, "body": body}], undo=[{"method": "PATCH", "path": path, "body": before}]))


# ---- teams and roles --------------------------------------------------------------------------------------------------------

def propose_manage_team_group(action: str, name: str, new_name: str | None = None, description: str | None = None) -> dict:
    """Teams (groups of people, e.g. 'Gurgaon sales'): add, rename or delete one. Put people in a team with propose_update_member."""
    _need("team.manage", "manage teams")
    act = str(action or "").strip().lower()
    q = db.session.query(Team).filter(Team.workspace_id == g.workspace.id)
    if act in ("add", "create", "new"):
        n = str(name or "").strip()[:80]
        if not n:
            raise ActionError("What should the team be called?")
        if q.filter(Team.name.ilike(n)).first():
            raise ActionError(f"There's already a team called {n}.")
        return _add(proposal("add_team", f"Add the team {n}", changes=[change("name", "Team", None, n)], url="/app/settings/team",
                             ops=[{"method": "POST", "path": "/api/v1/teams", "body": {"name": "{{name}}", "description": description}}],
                             undo=[{"method": "DELETE", "path": "/api/v1/teams/{{result.0.id}}"}]))
    t = q.filter(Team.name.ilike(str(name or "").strip())).first()
    if t is None:
        raise ActionError(f"There's no team called “{name}”. Teams: " + (", ".join(x.name for x in q.order_by(Team.name)) or "none yet") + ".")
    path = f"/api/v1/teams/{t.id}"
    if act in ("delete", "remove"):
        return _add(proposal("delete_team", f"Delete the team {t.name}", changes=[change("name", "Team", None, t.name, input="readonly")],
                             warning="Its people stay in the company without a team. This can't be undone.", ops=[{"method": "DELETE", "path": path}]))
    if act in ("rename", "edit"):
        if not new_name:
            raise ActionError("What's the new name?")
        return _add(proposal("update_team", f"Rename the team {t.name}", changes=[change("name", "Name", t.name, new_name.strip()[:80])],
                             ops=[{"method": "PATCH", "path": path, "body": {"name": "{{name}}", "description": t.description}}],
                             undo=[{"method": "PATCH", "path": path, "body": {"name": t.name, "description": t.description}}]))
    raise ActionError("For a team I can add, rename or delete.")


def _perm_keys(words) -> list[str]:
    from app.core.permissions import PERMISSIONS

    out = []
    for w in words or []:
        s = str(w).strip().lower().replace(" ", ".")
        if s in PERMISSIONS:
            out.append(s)
            continue
        hits = [p for p in PERMISSIONS if p.startswith(s + ".") or p == s]
        if not hits:
            raise ActionError(f"“{w}” isn't a permission. They look like leads.read, leads.delete, deals.update, team.manage.")
        out += hits
    return out


def propose_manage_role(action: str, name: str, like: str | None = None, add: list[str] | None = None, remove: list[str] | None = None,
                        new_name: str | None = None) -> dict:
    """Custom roles: add one (starting from an existing role's permissions), change its permissions or name, or delete it."""
    _feature("advanced_permissions", "Custom roles")
    _need("roles.manage", "manage roles")
    from app.services.ai.settings_actions import find_role

    act = str(action or "").strip().lower()
    mine = g.permissions
    if act in ("add", "create", "new"):
        n = str(name or "").strip()[:80]
        if not n:
            raise ActionError("What should the role be called?")
        base = set(find_role(like).permissions) if like else set()
        perms = sorted((base | set(_perm_keys(add))) - set(_perm_keys(remove)))
        if "*" in perms or ("*" not in mine and not set(perms) <= set(mine)):
            raise ActionError("A role can't have permissions you don't have yourself.")
        rows = [change("name", "Role", None, n), change("perms", "Can", None, None, input="readonly", display_to=", ".join(perms) or "Nothing yet")]
        return _add(proposal("add_role", f"Add the role {n}", changes=rows, url="/app/settings/roles",
                             description="Give it to people with propose_update_member, or when inviting them.",
                             ops=[{"method": "POST", "path": "/api/v1/roles", "body": {"name": "{{name}}", "permissions": perms}}],
                             undo=[{"method": "DELETE", "path": "/api/v1/roles/{{result.0.id}}"}]))
    r = find_role(name)
    if r.is_system or r.workspace_id != g.workspace.id:
        raise ActionError(f"{r.name} is a built-in role and can't be changed. Make a custom role like it instead.")
    path = f"/api/v1/roles/{r.id}"
    if act in ("delete", "remove"):
        return _add(proposal("delete_role", f"Delete the role {r.name}", changes=[change("name", "Role", None, r.name, input="readonly")],
                             warning="Anyone with this role must be given another role first. This can't be undone.", ops=[{"method": "DELETE", "path": path}]))
    perms = sorted((set(r.permissions) | set(_perm_keys(add))) - set(_perm_keys(remove)))
    if "*" not in mine and not set(perms) <= set(mine):
        raise ActionError("A role can't have permissions you don't have yourself.")
    nn = (new_name or r.name).strip()[:80]
    rows = []
    if nn != r.name:
        rows.append(_diff("name", "Name", r.name, nn))
    added, gone = sorted(set(perms) - set(r.permissions)), sorted(set(r.permissions) - set(perms))
    if added:
        rows.append(change("added", "Can now", None, ", ".join(added), input="readonly"))
    if gone:
        rows.append(change("removed", "Can no longer", None, ", ".join(gone), input="readonly"))
    if not rows:
        raise ActionError("Nothing to change: say which permissions to add or remove, or the new name.")
    return _add(proposal("update_role", f"Change the role {r.name}", changes=rows, url="/app/settings/roles",
                         description="Changes it for everyone with this role straight away.",
                         ops=[{"method": "PATCH", "path": path, "body": {"name": nn, "description": r.description, "permissions": perms}}],
                         undo=[{"method": "PATCH", "path": path, "body": {"name": r.name, "description": r.description, "permissions": sorted(r.permissions)}}]))


PROPOSERS = {"propose_manage_pipeline": propose_manage_pipeline, "propose_create_automation": propose_create_automation,
             "propose_update_automation": propose_update_automation, "propose_import": propose_import, "propose_merge_duplicates": propose_merge_duplicates,
             "propose_ignore_duplicates": propose_ignore_duplicates, "propose_manage_custom_field": propose_manage_custom_field,
             "propose_manage_team_group": propose_manage_team_group, "propose_manage_role": propose_manage_role}

_S = {"type": "string"}
_A = {"type": "array", "items": {"type": "string"}}
SPECS: list[dict] = [
    {"name": "propose_manage_pipeline", "description": "Deal pipelines: add, rename, make_default or delete a pipeline; add_stage, edit_stage (name, probability %, kind open|won|lost, colour) "
                                                       "or remove_stage (move_deals_to another stage when it has deals), or reorder_stages (order: every stage name in the new order, "
                                                       "or stage + position, 1 = first). pipeline defaults to the default one.",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "rename", "make_default", "delete", "add_stage", "edit_stage", "remove_stage",
                                                                                              "reorder_stages"]},
                                                       "pipeline": _S, "name": _S, "stage": _S, "probability": {"type": "integer"}, "kind": {"type": "string", "enum": ["open", "won", "lost"]},
                                                       "color": _S, "move_deals_to": _S, "order": {"type": "array", "items": _S}, "position": {"type": "integer"}},
                      "required": ["action"]}},
    {"name": "propose_create_automation", "description": "Make an automation: when trigger (lead.created, deal.created, deal.stage_changed with stage, task.completed, contact.updated, "
                                                         "form.submitted) happens, run steps in order. Each step: {action: send_email (to record|owner, subject, body) | create_task (title, "
                                                         "due_in_days, priority) | assign_user (user name, or round_robin) | add_tag (tag) | change_status (value) | send_notification (title, body, "
                                                         "to owner|admins) | delay (amount, unit minutes|hours|days) | create_activity (title) | ai_classify_lead | ai_extract_requirements | "
                                                         "ai_draft_reply (channel)}. Text can use {{first_name}}.",
     "input_schema": {"type": "object", "properties": {"name": _S, "trigger": _S, "stage": _S, "steps": {"type": "array", "items": {"type": "object"}},
                                                       "active": {"type": "boolean"}}, "required": ["trigger", "steps"]}},
    {"name": "propose_update_automation", "description": "Turn an automation on or off, rename it, delete it, test it (dry run, nothing is sent), or replace its "
                                                         "steps (action steps: steps in the same shape as propose_create_automation; trigger and stage optional).",
     "input_schema": {"type": "object", "properties": {"automation": _S, "action": {"type": "string", "enum": ["on", "off", "rename", "delete", "test", "steps"]}, "name": _S,
                                                       "steps": {"type": "array", "items": {"type": "object"}}, "trigger": _S, "stage": _S},
                      "required": ["automation", "action"]}},
    {"name": "propose_import", "description": "Import rows the user PASTED into the chat (CSV or copied from Excel, first line = headers) as leads, contacts (flat owners), companies, deals or projects. "
                                              "Up to 500 rows. A file on their device must go through Settings > Import.",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string", "enum": ["leads", "contacts", "companies", "deals", "projects"]}, "text": _S,
                                                       "skip_duplicates": {"type": "boolean"}}, "required": ["entity", "text"]}},
    {"name": "propose_merge_duplicates", "description": "Merge duplicate leads or contacts (flat owners; ids from find_duplicates) into the one to keep.",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string", "enum": ["lead", "contact"]}, "keep": _S, "merge": _A}, "required": ["entity", "keep", "merge"]}},
    {"name": "propose_ignore_duplicates", "description": "Mark leads or contacts (flat owners; ids from find_duplicates) as not duplicates.",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string", "enum": ["lead", "contact"]}, "records": _A}, "required": ["entity", "records"]}},
    {"name": "propose_manage_custom_field", "description": "Add, change (new_label, options, required) or delete a custom field on leads, contacts (flat owners), companies, deals or projects.",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "change", "delete"]}, "label": _S,
                                                       "on": {"type": "string", "enum": ["lead", "contact", "company", "deal", "project"]},
                                                       "field_type": {"type": "string", "enum": FIELD_TYPES}, "options": _A, "new_label": _S, "required": {"type": "boolean"}},
                      "required": ["action", "label"]}},
    {"name": "propose_manage_team_group", "description": "Teams (groups like 'Gurgaon sales'): add, rename or delete one.",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "rename", "delete"]}, "name": _S, "new_name": _S, "description": _S},
                      "required": ["action", "name"]}},
    {"name": "propose_manage_role", "description": "Custom roles: add (optionally like an existing role), change permissions (add/remove keys like leads.delete, or a group like 'deals') "
                                                   "or the name, or delete. Built-in roles can't be changed.",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "change", "delete"]}, "name": _S, "like": _S, "add": _A, "remove": _A,
                                                       "new_name": _S}, "required": ["action", "name"]}},
]
