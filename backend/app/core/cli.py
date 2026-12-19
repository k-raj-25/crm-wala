from __future__ import annotations

import getpass
import secrets

import click
from flask import Flask


def register_cli(app: Flask) -> None:
    @app.cli.command("seed-platform")
    def seed_platform_cmd():
        """Create/refresh plans, roles, permissions, feature flags, platform settings and email templates (idempotent)."""
        from app.core.tenant import bypass_scope
        from app.services.workspaces import seed_platform

        with bypass_scope():
            seed_platform()
        click.echo("Platform defaults seeded.")

    @app.cli.group("admin")
    def admin_group():
        """Super Admin accounts."""

    @admin_group.command("create")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.option("--role", type=click.Choice(["superadmin", "support", "finance"]), default="superadmin")
    @click.option("--password", default=None, help="Omit to be prompted (recommended) or to generate one with --generate")
    @click.option("--generate", is_flag=True)
    def admin_create(email, name, role, password, generate):
        from app.core.passwords import hash_password, password_problems
        from app.core.tenant import bypass_scope
        from app.extensions import db
        from app.models import AdminUser

        if generate:
            password = secrets.token_urlsafe(18)
            click.echo(f"Generated password (shown once): {password}")
        elif not password:
            password = getpass.getpass("Password: ")
        if len(password) < 12 or password_problems(password):
            raise click.ClickException("Password must be 12+ characters with letters and numbers.")
        with bypass_scope():
            if db.session.query(AdminUser).filter_by(email=email.lower()).first():
                raise click.ClickException("An admin with that email already exists.")
            db.session.add(AdminUser(email=email.lower(), name=name, password_hash=hash_password(password), role=role))
            db.session.commit()
        click.echo(f"Created {role} admin {email}. 2FA enrolment happens at first login.")

    @admin_group.command("bootstrap")
    def admin_bootstrap():
        """Create the first admin from ADMIN_BOOTSTRAP_EMAIL / ADMIN_BOOTSTRAP_PASSWORD if no admin exists yet (for hosts without a shell)."""
        import os

        from app.core.passwords import hash_password, password_problems
        from app.core.tenant import bypass_scope
        from app.extensions import db
        from app.models import AdminUser

        email, password = (os.environ.get("ADMIN_BOOTSTRAP_EMAIL") or "").strip().lower(), os.environ.get("ADMIN_BOOTSTRAP_PASSWORD") or ""
        if not email or not password:
            click.echo("No ADMIN_BOOTSTRAP_EMAIL/PASSWORD set; skipping.")
            return
        with bypass_scope():
            if db.session.query(AdminUser).count():
                click.echo("An admin already exists; skipping bootstrap.")
                return
            if len(password) < 12 or password_problems(password):
                # Never fail the boot over this: the API must still start. Fix the variable and redeploy.
                click.echo("WARNING: ADMIN_BOOTSTRAP_PASSWORD must be 12+ characters with letters and numbers; no admin was created.")
                return
            db.session.add(AdminUser(email=email, name=os.environ.get("ADMIN_BOOTSTRAP_NAME", "Platform Admin"), password_hash=hash_password(password), role="superadmin"))
            db.session.commit()
        click.echo(f"Created superadmin {email}. Remove ADMIN_BOOTSTRAP_PASSWORD from the environment now; 2FA enrolment happens at first sign-in.")

    @app.cli.group("jobs")
    def jobs_group():
        """Run background jobs once (useful without a worker)."""

    @jobs_group.command("run")
    def jobs_run():
        from app.jobs import tasks

        for fn in (tasks.billing_lifecycle, tasks.resume_automations, tasks.send_scheduled_emails, tasks.send_reminders, tasks.send_scheduled_reports):
            click.echo(f"{fn.name}: {fn()}")

    @app.cli.command("seed-sample")
    @click.option("--reset", "do_reset", is_flag=True, help="Only remove previously seeded sample customers")
    @click.option("--force", is_flag=True, help="Allow in production (not recommended)")
    def seed_sample_cmd(do_reset, force):
        """Synthetic customers (sample-*) so Super Admin dashboards have data in development."""
        from app.config import Config

        if Config.ENV == "production" and not force:
            raise click.ClickException("Refusing to seed sample data in production.")
        from app.seeds import sample_platform

        if do_reset:
            click.echo(f"Removed {sample_platform.reset()} sample workspaces.")
            return
        click.echo(f"Seeded {sample_platform.seed()}")

    @app.cli.command("lead-duplicates")
    def lead_duplicates_cmd():
        """List leads that share a phone number inside one company (read-only; nothing is changed)."""
        from app.core.tenant import bypass_scope
        from app.services import lead_dedupe

        with bypass_scope():
            rows = lead_dedupe.report()
        for r in rows:
            click.echo(f"company {r['workspace_id']}  number …{r['phone_key'][-4:]}  {r['leads']} leads: {', '.join(r['lead_ids'])}")
        click.echo(f"{len(rows)} duplicated number(s), {sum(r['leads'] for r in rows)} leads involved.")

    @app.cli.command("addon-usage")
    @click.option("--apply", is_flag=True, help="Switch on, for each workspace, the add-on packs it already uses.")
    def addon_usage_cmd(apply):
        """Starter mode: list the add-on packs each workspace already uses (data or a connection). Read-only without --apply."""
        from app.core.features import PACKS
        from app.core.tenant import bypass_scope
        from app.services import addon_usage

        with bypass_scope():
            rows = addon_usage.report()
            for r in rows:
                names = ", ".join(PACKS[p]["name"] for p in r["used"]) or "basic only"
                on = ", ".join(PACKS[p]["name"] for p in r["addons"] if p in PACKS) or "none"
                click.echo(f"{r['workspace'].name}  ({r['workspace'].id})\n  uses: {names}\n  on now: {on}")
            if apply:
                click.echo(f"Switched on used packs for {addon_usage.apply(rows)} workspace(s).")
            else:
                click.echo(f"{len(rows)} workspace(s). Run again with --apply to switch on what each one uses.")

    @app.cli.command("lead-phone-guard")
    def lead_phone_guard_cmd():
        """Add the database guard (one live lead per number per company). Refuses while duplicates exist."""
        from sqlalchemy import text

        from app.core.tenant import bypass_scope
        from app.extensions import db
        from app.services import lead_dedupe

        with bypass_scope():
            if lead_dedupe.report():
                raise click.ClickException("Duplicates still exist. Run `flask lead-duplicates`, sort them out, then try again.")
            db.session.execute(text("DROP INDEX IF EXISTS ix_leads_ws_phone_key"))
            db.session.execute(text("CREATE UNIQUE INDEX ix_leads_ws_phone_key ON leads (workspace_id, phone_key) WHERE deleted_at IS NULL AND phone_key IS NOT NULL"))
            db.session.commit()
        click.echo("Guard added.")

    @app.cli.command("seed-project-details")
    @click.option("--workspace", "slug", default=None, help="Only this workspace (its slug). Default: every workspace")
    @click.option("--force", is_flag=True, help="Allow in production (not recommended)")
    def seed_project_details_cmd(slug, force):
        """Give existing projects sample details they are missing: RERA, amenities, sizes with floor plans, photos and a brochure."""
        from app.config import Config

        if Config.ENV == "production" and not force:
            raise click.ClickException("Refusing to add sample project details in production. Use --force if you really mean it.")
        from app.core.tenant import bypass_scope
        from app.extensions import db
        from app.models import Project, Workspace
        from app.seeds.project_media import fill_project

        from sqlalchemy import inspect

        if "sizes" not in {c["name"] for c in inspect(db.engine).get_columns("projects")}:
            raise click.ClickException("This database doesn't have the projects.sizes column yet. Run `flask db upgrade` first, or if your database's "
                                       "migration history is out of step, add it by hand: ALTER TABLE projects ADD COLUMN sizes JSONB NOT NULL DEFAULT '[]'::jsonb;")
        with bypass_scope():
            q = db.session.query(Project).filter(Project.deleted_at.is_(None))
            if slug:
                ws = db.session.query(Workspace).filter_by(slug=slug).one_or_none()
                if ws is None:
                    raise click.ClickException(f"No workspace with slug {slug!r}")
                q = q.filter(Project.workspace_id == ws.id)
            n = 0
            try:
                for p in q.order_by(Project.created_at).all():
                    added = fill_project(p, p.owner_id)
                    if added:
                        n += 1
                        click.echo(f"  {p.name}: {', '.join(added)}")
                db.session.commit()
            except Exception:
                db.session.rollback()  # so the real error shows, not "current transaction is aborted"
                raise
        click.echo(f"Added sample details to {n} project{'' if n == 1 else 's'}.")

    @app.cli.command("seed-learn-demo")
    @click.option("--workspace", "slug", default=None, help="Workspace slug (default: the demo workspace)")
    @click.option("--force", is_flag=True, help="Allow in production (not recommended)")
    def seed_learn_demo_cmd(slug, force):
        """Add demo Learn & Grow content (training videos, guides, society notes, progress) to a workspace, once."""
        from app.config import Config

        if Config.ENV == "production" and not force:
            raise click.ClickException("Refusing to add demo content in production. Use --force if you really mean it.")
        from app.core.tenant import bypass_scope, tenant_scope
        from app.extensions import db
        from app.models import Project, Role, User, Workspace, WorkspaceMember
        from app.seeds.demo import SLUG
        from app.seeds.learn_demo import seed_learn

        with bypass_scope():
            ws = db.session.query(Workspace).filter_by(slug=slug or SLUG).first()
            if not ws:
                raise click.ClickException(f"No workspace with slug {slug or SLUG!r}. Run `flask seed-demo` first or pass --workspace.")
            owner = db.session.get(User, ws.owner_id)
            rows = (db.session.query(User, Role.key).join(WorkspaceMember, WorkspaceMember.user_id == User.id).join(Role, Role.id == WorkspaceMember.role_id)
                    .filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active").all())
            order = {"manager": 0, "sales_rep": 1, "owner": 2, "admin": 3}
            team = [u for u, _ in sorted(rows, key=lambda r: order.get(r[1], 4))]
            with tenant_scope(ws.id):
                projects = db.session.query(Project).filter(Project.workspace_id == ws.id, Project.deleted_at.is_(None)).order_by(Project.created_at).all()
                info = seed_learn(ws, owner, team, projects)
                db.session.commit()
        click.echo(f"{ws.name}: {info}")

    @app.cli.command("demo-data")
    @click.option("--workspace", "targets", default=None,
                  help="Workspace slug, or the email of its owner; several comma-separated. Default: the demo workspace")
    @click.option("--only", default=None, help="Some of: marketing, plan, learn, societies, brokers (comma-separated). Default: all five")
    @click.option("--remove", is_flag=True, help="Take the demo data out again")
    @click.option("--refresh", is_flag=True, help="Take it out and add it again, dated from today")
    @click.option("--force", is_flag=True, help="Allow in production (not recommended)")
    def demo_data_cmd(targets, only, remove, refresh, force):
        """Demo data for Reports › Marketing & ROI, Today's Plan (with Performance), Learn & Grow, Gurgaon's societies and Broker Requirements in a workspace that
        already exists. Each part is added once, so running it again (on every deploy, say) changes nothing."""
        from app.config import Config

        if Config.ENV == "production" and not force:
            raise click.ClickException("Refusing to add demo data in production. Use --force if you really mean it.")
        from app.core.tenant import bypass_scope, tenant_scope
        from app.extensions import db
        from app.models import User, Workspace
        from app.seeds import feature_demo
        from app.seeds.demo import SLUG

        parts = tuple(p.strip() for p in (only or ",".join(feature_demo.PARTS)).split(",") if p.strip())
        bad = set(parts) - set(feature_demo.PARTS)
        if bad:
            raise click.ClickException(f"Unknown part {', '.join(sorted(bad))}. Use marketing, plan, learn, societies or brokers.")
        with bypass_scope():
            found: list = []
            for t in [x.strip() for x in (targets or SLUG).split(",") if x.strip()]:
                if "@" in t:
                    u = db.session.query(User).filter(User.email.ilike(t)).first()
                    rows = db.session.query(Workspace).filter(Workspace.owner_id == u.id, Workspace.deleted_at.is_(None)).all() if u else []
                else:
                    rows = db.session.query(Workspace).filter(Workspace.slug == t, Workspace.deleted_at.is_(None)).all()
                if not rows:
                    raise click.ClickException(f"No workspace found for {t!r}. Pass its slug or its owner's email.")
                found += [w for w in rows if w.id not in {f.id for f in found}]
            for ws in found:
                with tenant_scope(ws.id):
                    if remove or refresh:
                        info = feature_demo.remove(ws, parts)
                        db.session.commit()
                        click.echo(f"{ws.name} ({ws.slug}): removed {info}")
                    if not remove:
                        info = feature_demo.seed(ws, parts)
                        db.session.commit()
                        click.echo(f"{ws.name} ({ws.slug}): {info}")

    @app.cli.command("seed-demo")
    @click.option("--reset", is_flag=True, help="Delete and recreate the demo workspace")
    @click.option("--plan", default="trial", help="trial (default) or a paid plan key such as growth")
    @click.option("--force", is_flag=True, help="Allow in production (not recommended)")
    def seed_demo_cmd(reset, plan, force):
        """Create a clearly-separated demo workspace (is_demo=true) with realistic data."""
        from app.config import Config

        if Config.ENV == "production" and not force:
            raise click.ClickException("Refusing to seed demo data in production. Use --force if you really mean it.")
        from app.seeds.demo import seed_demo

        info = seed_demo(reset=reset, plan=plan)
        click.echo(f"Demo workspace ready.\n  Login: {info['email']} / {info['password']}\n  Workspace: {info['workspace']}\n  Records: {info['counts']}")
