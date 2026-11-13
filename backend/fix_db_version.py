"""Bring the migration record up to date when tables were made by hand.

`flask db upgrade` fails with 'relation "first_calls" already exists' when the first-call (and welcome) tables were
created by the catch-up SQL, because the database's migration record still says it is older. This looks at which
tables really exist, moves the record to match (never backwards), and then `flask db upgrade` adds only what's missing.

Run from the backend folder, with the venv active:
    python fix_db_version.py
    flask db upgrade
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from sqlalchemy import text  # noqa: E402

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402

# oldest first; each step needs everything before it
ORDER = ["0014_lead_areas", "0015_auto_welcome", "0015_first_call_sla", "0016_merge_0015_heads", "0017_training",
         "0018_rental_agreements", "0019_training_sandbox"]

app = create_app()
with app.app_context():
    con = db.session.connection()

    def table(name: str) -> bool:
        return bool(con.execute(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": f"public.{name}"}).scalar())

    def column(t: str, c: str) -> bool:
        return bool(con.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name=:t AND column_name=:c"),
                                {"t": t, "c": c}).scalar())

    current = [r[0] for r in con.execute(text("SELECT version_num FROM alembic_version"))]
    print("Migration record now says:", ", ".join(current) or "(empty)")

    have = {
        "0014_lead_areas": column("leads", "locations"),
        "0015_auto_welcome": table("welcome_messages"),
        "0015_first_call_sla": table("first_calls"),
        "0017_training": table("training_progress"),
        "0018_rental_agreements": table("rental_agreements"),
        "0019_training_sandbox": table("training_events") and column("workspaces", "sandbox_of"),
    }
    files = {p.stem for p in Path("migrations/versions").glob("*.py")}

    if not have["0014_lead_areas"]:
        print("Lead areas (0014) aren't in the database yet, so nothing was changed. Run: flask db upgrade")
        sys.exit(0)
    if have["0015_auto_welcome"] and have["0015_first_call_sla"]:
        target = "0016_merge_0015_heads"
        for rev in ("0017_training", "0018_rental_agreements", "0019_training_sandbox"):
            if rev in files and have[rev]:
                target = rev
            else:
                break
        targets = [target]
    else:
        # only one of the two 0015 tables exists: record that branch, upgrade makes the other
        targets = [r for r in ("0015_auto_welcome", "0015_first_call_sla") if have[r]] or ["0014_lead_areas"]

    def rank(rev: str) -> int:
        return ORDER.index(rev) if rev in ORDER else (len(ORDER) if rev > ORDER[-1] else -1)

    if current and max(rank(r) for r in current) >= max(rank(t) for t in targets):
        print("The record is already up to date; nothing changed. Run: flask db upgrade")
        sys.exit(0)

    con.execute(text("DELETE FROM alembic_version"))
    for t in targets:
        con.execute(text("INSERT INTO alembic_version (version_num) VALUES (:v)"), {"v": t})
    db.session.commit()
    print("Migration record moved to:", ", ".join(targets))
    print("Now run: flask db upgrade")
