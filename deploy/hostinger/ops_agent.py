#!/usr/bin/env python3
"""CRM Wala server helper: the part of the Admin panel's "Server" pages that has to run on the VPS itself.

Runs as root under systemd (crmwala-ops.service, installed by install-ops-agent.sh). Python standard library only.

How it talks to the CRM, with no network port of its own:
  DATA_DIR/ops/inbox/requests/<id>.json   the API (inside its container) asks for a task here
  DATA_DIR/ops/inbox/settings.json        backup schedule chosen in the Admin panel
  DATA_DIR/ops/out/state.json             server health, containers, backups, version (rewritten every 30 s)
  DATA_DIR/ops/out/metrics.jsonl          one line a minute for the charts (7 days)
  DATA_DIR/ops/out/jobs/<id>.json|.log    each task's status and output
  DATA_DIR/ops/out/downloads/             backup copies the Admin panel may download (deleted after 30 minutes)
The API can write only to inbox/; everything in out/ is written by this helper. Only the fixed tasks below exist, their
arguments are checked here again, and commands are run without a shell, so a request can never become a free command.

It also does the scheduled work, so nothing has to be run by hand or from cron: the nightly backup, a weekly check that
the newest backup really restores, and a weekly disk clean-up.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pwd
import queue
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ENV_FILE = os.path.join(HERE, ".env")
COMPOSE = os.path.join(HERE, "docker-compose.prod.yml")
APP_UID = 10001  # the user inside the API image
SELF_MTIME = os.path.getmtime(os.path.abspath(__file__))


def env_val(key: str, default: str = "") -> str:
    try:
        with open(ENV_FILE) as f:
            for line in f:
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return default


DATA_DIR = os.environ.get("CRM_DATA_DIR") or env_val("DATA_DIR", "/srv/crmwala")
OPS = os.path.join(DATA_DIR, "ops")
INBOX, OUT = os.path.join(OPS, "inbox"), os.path.join(OPS, "out")
REQUESTS, SETTINGS = os.path.join(INBOX, "requests"), os.path.join(INBOX, "settings.json")
JOBS, DOWNLOADS = os.path.join(OUT, "jobs"), os.path.join(OUT, "downloads")
STATE, METRICS = os.path.join(OUT, "state.json"), os.path.join(OUT, "metrics.jsonl")
SCHEDULE, VERIFIED = os.path.join(OUT, "schedule.json"), os.path.join(OUT, "verified.json")
BACKUPS = os.path.join(DATA_DIR, "backups", "db")
CERT = "/etc/letsencrypt/live/crmwala/cert.pem"

DUMP_RE = re.compile(r"^crm-\d{8}-\d{4,6}\.dump$")
ID_RE = re.compile(r"^[0-9a-f]{32}$")
SERVICES = ("api", "worker", "web", "admin")
CONTAINERS = ("postgres", "redis", "api", "worker", "web", "admin")
LOG_SOURCES = {
    "api": ("docker", "api"), "worker": ("docker", "worker"), "web": ("docker", "web"), "admin": ("docker", "admin"),
    "postgres": ("docker", "postgres"), "redis": ("docker", "redis"),
    "nginx_access": ("file", "/var/log/nginx/access.log"), "nginx_error": ("file", "/var/log/nginx/error.log"),
    "coturn": ("journal", ["-u", "coturn"]), "security": ("journal", ["-u", "ssh", "-u", "fail2ban"]),
    "system": ("journal", ["-p", "warning"]), "helper": ("journal", ["-u", "crmwala-ops"]),
    "deploy_runner": ("journal", ["-u", "actions.runner.*"]),
}
HEAVY = {"backup", "restore", "verify_backup", "deploy", "rollback", "restart", "cleanup", "renew_cert"}
QUICK = {"logs", "prepare_download"}
TIMEOUTS = {"backup": 3600, "restore": 7200, "verify_backup": 3600, "deploy": 3600, "rollback": 900, "restart": 600,
            "cleanup": 1800, "renew_cert": 600, "logs": 60, "prepare_download": 900}
DEFAULT_SETTINGS = {"backup_enabled": True, "backup_time": "02:30", "keep_days": 14, "verify_weekly": True, "cleanup_weekly": True}

heavy_q: "queue.Queue[dict]" = queue.Queue()
busy = threading.Event()
refresh = threading.Event()  # a task just changed the server: rewrite state.json now, not in up to 30 s


def log(msg: str) -> None:
    print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def write_json(path: str, data, mode: int = 0o644) -> None:
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def read_json(path: str, default=None, nofollow: bool = False, limit: int = 1 << 20):
    try:
        fd = os.open(path, os.O_RDONLY | (os.O_NOFOLLOW if nofollow else 0))
    except OSError:
        return default
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            return default
        with os.fdopen(fd) as f:
            fd = -1
            return json.load(f)
    except (OSError, ValueError):
        return default
    finally:
        if fd >= 0:
            os.close(fd)


def ensure_dirs() -> None:
    for d, mode, owner in ((OPS, 0o755, (0, 0)), (INBOX, 0o755, (APP_UID, APP_UID)), (REQUESTS, 0o700, (APP_UID, APP_UID)),
                           (OUT, 0o755, (0, 0)), (JOBS, 0o755, (0, 0)), (DOWNLOADS, 0o750, (0, APP_UID))):
        os.makedirs(d, exist_ok=True)
        os.chown(d, *owner)
        os.chmod(d, mode)


def settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    got = read_json(SETTINGS, {}, nofollow=True, limit=16384) or {}
    if isinstance(got, dict):
        if isinstance(got.get("backup_enabled"), bool):
            s["backup_enabled"] = got["backup_enabled"]
        if isinstance(got.get("backup_time"), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", got["backup_time"]):
            s["backup_time"] = got["backup_time"]
        if isinstance(got.get("keep_days"), int) and 1 <= got["keep_days"] <= 365:
            s["keep_days"] = got["keep_days"]
        for k in ("verify_weekly", "cleanup_weekly"):
            if isinstance(got.get(k), bool):
                s[k] = got[k]
    return s


def run(cmd: list[str], timeout: int = 60, **kw) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def dc(*args: str) -> list[str]:
    return ["docker", "compose", "-f", COMPOSE, "--env-file", ENV_FILE, *args]


def repo_owner() -> str:
    try:
        return pwd.getpwuid(os.stat(REPO).st_uid).pw_name
    except (KeyError, OSError):
        return "root"


def as_owner(cmd: list[str]) -> list[str]:
    """deploy.sh changes the checkout, so it runs as the user that owns it (crmdeploy once the GitHub runner is set up),
    never leaving root-owned files the automatic deploys can't update."""
    owner = repo_owner()
    return cmd if owner == "root" else ["runuser", "-u", owner, "--", *cmd]


# ---- tasks ----------------------------------------------------------------------------------------------------------

def backup_path(name) -> str:
    if not isinstance(name, str) or not DUMP_RE.match(name):
        raise ValueError("Unknown backup file")
    p = os.path.join(BACKUPS, name)
    if os.path.realpath(p) != p or not os.path.isfile(p):
        raise ValueError("That backup file doesn't exist any more")
    return p


def latest_backup() -> str:
    files = sorted((f for f in os.listdir(BACKUPS) if DUMP_RE.match(f)), reverse=True) if os.path.isdir(BACKUPS) else []
    if not files:
        raise ValueError("There is no backup yet")
    return files[0]


def validate(action: str, args: dict) -> dict:
    """Second check of everything the API sent (the API checks too). Returns the cleaned arguments."""
    if action == "restore":
        backup_path(args.get("file"))
        return {"file": args["file"]}
    if action in ("verify_backup", "prepare_download"):
        f = args.get("file") or (latest_backup() if action == "verify_backup" else None)
        backup_path(f)
        return {"file": f}
    if action == "restart":
        svc = args.get("service", "all")
        if svc not in (*SERVICES, "all"):
            raise ValueError("Unknown service")
        return {"service": svc}
    if action == "deploy":
        pull = bool(args.get("pull"))
        if pull and repo_owner() != "root":
            raise ValueError("Automatic deploys own the code on this server; merge into main to deploy new code")
        return {"pull": pull}
    if action == "logs":
        src, lines = args.get("source"), args.get("lines", 300)
        if src not in LOG_SOURCES or not isinstance(lines, int) or not 10 <= lines <= 5000:
            raise ValueError("Unknown log source")
        return {"source": src, "lines": lines}
    if action in ("backup", "rollback", "cleanup", "renew_cert"):
        return {}
    raise ValueError("Unknown task")


def tail_file(path: str, lines: int) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size, block, data = f.tell(), 65536, b""
            while size > 0 and data.count(b"\n") <= lines:
                step = min(block, size)
                size -= step
                f.seek(size)
                data = f.read(step) + data
            return b"\n".join(data.splitlines()[-lines:]).decode("utf-8", "replace")
    except OSError as e:
        return f"(can't read {path}: {e.strerror})"


class Job:
    def __init__(self, req: dict):
        self.id, self.action, self.args = req["id"], req["action"], req.get("args") or {}
        self.meta = {"id": self.id, "action": self.action, "args": self.args, "requested_by": str(req.get("requested_by") or "")[:120],
                     "requested_at": req.get("requested_at") or now_iso(), "status": "queued", "result": {}}
        self.path, self.logpath = os.path.join(JOBS, f"{self.id}.json"), os.path.join(JOBS, f"{self.id}.log")

    def save(self) -> None:
        write_json(self.path, self.meta)

    def out(self, text: str) -> None:
        with open(self.logpath, "a") as f:
            f.write(text if text.endswith("\n") else text + "\n")

    def sh(self, cmd: list[str], timeout: int | None = None, stdin=None, env: dict | None = None) -> int:
        """Run a command, streaming its output into the task log as it happens."""
        self.out(f"$ {' '.join(c if c != ENV_FILE else '.env' for c in cmd)}")
        with open(self.logpath, "a") as f:
            try:
                p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=stdin or subprocess.DEVNULL, cwd=HERE,
                                     env={**os.environ, **(env or {})})
            except OSError as e:
                f.write(f"Couldn't start: {e}\n")
                return 127
            try:
                return p.wait(timeout=timeout or TIMEOUTS.get(self.action, 600))
            except subprocess.TimeoutExpired:
                p.kill()
                f.write("Stopped: it took too long.\n")
                return 124

    def run(self) -> None:
        self.meta.update(status="running", started_at=now_iso())
        self.save()
        code = 1
        try:
            code = getattr(self, f"do_{self.action}")()
        except Exception as e:  # noqa: BLE001 - the task log must say what happened
            self.out(f"Error: {e}")
            log(traceback.format_exc())
        self.meta.update(status="succeeded" if code == 0 else "failed", exit_code=code, finished_at=now_iso())
        self.save()
        log(f"task {self.action} {self.id[:8]} {self.meta['status']}")
        if self.action not in QUICK:
            refresh.set()

    # each do_* returns an exit code
    def do_backup(self) -> int:
        code = self.sh(["bash", os.path.join(HERE, "backup.sh")], env={"BACKUP_KEEP_DAYS": str(settings()["keep_days"])})
        if code == 0:
            self.meta["result"] = {"file": latest_backup()}
        return code

    def do_restore(self) -> int:
        self.out("The CRM is offline for a minute or two while the backup is put back. A safety backup of the current data is made first.")
        return self.sh(["bash", os.path.join(HERE, "restore.sh"), "--yes", backup_path(self.args["file"])])

    def do_verify_backup(self) -> int:
        """Restore the backup into a throwaway database, count the main records, drop it. The live data is never touched."""
        name = self.args["file"]
        path = backup_path(name)
        psql = dc("exec", "-T", "postgres", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1")
        self.sh(psql + ["-c", "DROP DATABASE IF EXISTS crm_verify WITH (FORCE)"])
        if self.sh(psql + ["-c", "CREATE DATABASE crm_verify"]) != 0:
            return 1
        try:
            with open(path, "rb") as f:
                code = self.sh(dc("exec", "-T", "postgres", "pg_restore", "-U", "postgres", "-d", "crm_verify", "--no-owner", "--exit-on-error"), stdin=f)
            counts = {}
            if code == 0:
                for t in ("workspaces", "users", "leads", "contacts", "deals", "projects", "chat_messages"):
                    rc, outp = run(psql + ["-d", "crm_verify", "-tAc", f"select count(*) from {t}"], timeout=120)
                    if rc == 0 and outp.strip().isdigit():
                        counts[t] = int(outp.strip())
                rc, ver = run(psql + ["-d", "crm_verify", "-tAc", "select string_agg(version_num, ',') from alembic_version"], timeout=60)
                self.out("Records found: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
                self.out(f"Database version: {ver.strip()}")
                code = 0 if "workspaces" in counts else 1
            self.meta["result"] = {"file": name, "counts": counts}
            v = read_json(VERIFIED, {}) or {}
            v[name] = {"ok": code == 0, "at": now_iso(), "counts": counts}
            write_json(VERIFIED, {k: v[k] for k in sorted(v)[-60:]})
            return code
        finally:
            self.sh(psql + ["-c", "DROP DATABASE IF EXISTS crm_verify WITH (FORCE)"])

    def do_deploy(self) -> int:
        cmd = ["bash", os.path.join(HERE, "deploy.sh"), "--auto-rollback"] + ([] if self.args.get("pull") else ["--no-pull"])
        return self.sh(as_owner(cmd))

    def do_rollback(self) -> int:
        return self.sh(as_owner(["bash", os.path.join(HERE, "deploy.sh"), "--rollback"]))

    def do_restart(self) -> int:
        svc = self.args.get("service", "all")
        return self.sh(dc("restart", *(SERVICES if svc == "all" else (svc,))))

    def unused_image_refs(self) -> list[str]:
        """Images no container uses, except the live and :previous (rollback) versions of our own apps."""
        rc, ids_out = run(["docker", "ps", "-a", "--no-trunc", "--format", "{{.ID}}"], timeout=60)
        if rc != 0:
            raise RuntimeError("Couldn't list containers: " + ids_out.strip()[:300])
        keep: set[str] = set()
        for cid in ids_out.split():
            rc, img = run(["docker", "inspect", "-f", "{{.Image}}", cid], timeout=60)
            if rc == 0 and img.strip():
                keep.add(img.strip())
        rc, listing = run(["docker", "image", "ls", "-a", "--no-trunc", "--format", "{{.ID}}\t{{.Repository}}\t{{.Tag}}"], timeout=60)
        if rc != 0:
            raise RuntimeError("Couldn't list images: " + listing.strip()[:300])
        rows = [ln.split("\t") for ln in listing.splitlines() if ln.count("\t") == 2]
        for iid, repo, tag in rows:
            if repo.startswith("crmwala/") and tag in ("latest", "previous"):
                keep.add(iid)
        refs = []
        for iid, repo, tag in rows:
            if iid in keep:
                continue
            refs.append(iid if repo == "<none>" or tag == "<none>" else f"{repo}:{tag}")
        return refs

    def do_cleanup(self) -> int:
        before = shutil.disk_usage("/").free
        failed = 0
        # Build cache: everything unused (the next deploy just rebuilds what it needs, a bit slower).
        if self.sh(["docker", "builder", "prune", "-af"]) != 0:
            failed += 1
        # Images: old app versions and unused ones, but never what a container uses or the rollback copy.
        try:
            refs = self.unused_image_refs()
        except Exception as e:  # noqa: BLE001
            self.out(f"Error: {e}")
            refs = []
            failed += 1
        self.out(f"{len(refs)} unused image(s) to remove.")
        for ref in refs:
            self.sh(["docker", "rmi", ref])  # one that is still needed refuses by itself; that is fine
        self.sh(["docker", "image", "prune", "-f"])
        self.sh(["journalctl", "--vacuum-size=200M"])
        self.sh(["apt-get", "clean"])
        freed = max(shutil.disk_usage("/").free - before, 0)
        self.out(f"Freed {freed / 1e9:.2f} GB.")
        self.meta["result"] = {"freed_bytes": freed}
        if failed:
            self.out("Some clean-up steps failed - see the lines above.")
        return 1 if failed else 0

    def do_renew_cert(self) -> int:
        return self.sh(["certbot", "renew", "--no-random-sleep-on-renew"])

    def do_logs(self) -> int:
        kind, target = LOG_SOURCES[self.args["source"]]
        n = str(self.args.get("lines", 300))
        if kind == "file":
            self.out(tail_file(target, int(n)))
            return 0
        if kind == "docker":
            return self.sh(dc("logs", "--no-color", "--no-log-prefix", "--timestamps", "--tail", n, target))
        return self.sh(["journalctl", "--no-pager", "-o", "short-iso", "-n", n, *target])

    def do_prepare_download(self) -> int:
        name = self.args["file"]
        dest = os.path.join(DOWNLOADS, f"{self.id}.dump")
        shutil.copyfile(backup_path(name), dest)
        os.chown(dest, 0, APP_UID)
        os.chmod(dest, 0o640)
        self.meta["result"] = {"file": name, "download": f"{self.id}.dump", "size": os.path.getsize(dest)}
        self.out(f"{name} is ready to download for the next 30 minutes.")
        return 0


def submit(req: dict) -> None:
    job = Job(req)
    try:
        job.args = job.meta["args"] = validate(job.action, job.args)
    except (ValueError, OSError) as e:
        job.meta.update(status="failed", exit_code=2, finished_at=now_iso(), error=str(e))
        job.out(f"Not started: {e}")
        job.save()
        return
    job.save()
    if job.action in QUICK:
        threading.Thread(target=job.run, daemon=True).start()
    else:
        heavy_q.put(job)


def heavy_worker() -> None:
    while True:
        job = heavy_q.get()
        busy.set()
        try:
            job.run()
        finally:
            busy.clear()


def read_requests() -> None:
    try:
        names = sorted(os.listdir(REQUESTS))
    except OSError:
        return
    for n in names:
        p = os.path.join(REQUESTS, n)
        if not n.endswith(".json"):
            continue
        req = read_json(p, None, nofollow=True, limit=65536)
        try:
            os.unlink(p)
        except OSError:
            pass
        if not isinstance(req, dict) or not ID_RE.match(str(req.get("id", ""))) or req.get("action") not in HEAVY | QUICK \
                or not isinstance(req.get("args", {}), dict) or os.path.exists(os.path.join(JOBS, f"{req['id']}.json")):
            log(f"ignored request {n}")
            continue
        submit(req)


# ---- schedule -------------------------------------------------------------------------------------------------------

def scheduled(action: str, args: dict | None = None) -> None:
    submit({"id": os.urandom(16).hex(), "action": action, "args": args or {}, "requested_by": "Schedule", "requested_at": now_iso()})


def db_running() -> bool:
    rc, out = run(dc("ps", "--status", "running", "-q", "postgres"), timeout=30)
    return rc == 0 and bool(out.strip())


def run_schedule() -> None:
    s, now = settings(), dt.datetime.now()
    done = read_json(SCHEDULE, {}) or {}
    today, hm = now.date().isoformat(), now.strftime("%H:%M")
    due = (s["backup_enabled"] and hm >= s["backup_time"] and done.get("backup") != today) or (now.weekday() == 6 and done.get("verify") != today)
    if due and not db_running():
        return  # not deployed yet, or mid-restart: try again next minute instead of recording a failed backup
    if s["backup_enabled"] and hm >= s["backup_time"] and done.get("backup") != today:
        done["backup"] = today
        scheduled("backup")
    if now.weekday() == 6:  # Sunday: check the newest backup really restores, then tidy the disk
        bh, bm = map(int, s["backup_time"].split(":"))
        after_backup = (now.hour * 60 + now.minute) >= bh * 60 + bm + 45
        if s["verify_weekly"] and after_backup and done.get("verify") != today and os.path.isdir(BACKUPS) and any(DUMP_RE.match(f) for f in os.listdir(BACKUPS)):
            done["verify"] = today
            scheduled("verify_backup")
        if s["cleanup_weekly"] and hm >= "04:30" and done.get("cleanup") != today:
            done["cleanup"] = today
            scheduled("cleanup")
    write_json(SCHEDULE, done)


def tidy() -> None:
    cutoff = time.time()
    for n in os.listdir(DOWNLOADS):
        p = os.path.join(DOWNLOADS, n)
        if os.path.getmtime(p) < cutoff - 1800:
            os.unlink(p)
    jobs = sorted((os.path.join(JOBS, n) for n in os.listdir(JOBS) if n.endswith(".json")), key=os.path.getmtime)
    reads = [p for p in jobs if (read_json(p, {}) or {}).get("action") == "logs"]
    old = [p for p in reads if os.path.getmtime(p) < cutoff - 900]  # log reads are kept 15 minutes
    rest = [p for p in jobs if p not in set(reads)]
    for p in old + rest[:-300]:  # keep the last 300 real tasks (backups, restores, deploys...)
        for q in (p, p[:-5] + ".log"):
            try:
                os.unlink(q)
            except OSError:
                pass
    try:
        if os.path.getsize(METRICS) > 3_000_000:  # ~7 days at one line a minute
            with open(METRICS) as f:
                lines = f.readlines()[-10080:]
            with open(METRICS + ".tmp", "w") as f:
                f.writelines(lines)
            os.chmod(METRICS + ".tmp", 0o644)
            os.replace(METRICS + ".tmp", METRICS)
    except OSError:
        pass


# ---- state & metrics ------------------------------------------------------------------------------------------------

_cpu_prev: tuple[int, int] | None = None
_net_prev: tuple[float, int, int] | None = None
_slow: dict = {}
_slow_at = 0.0


def cpu_percent() -> float | None:
    global _cpu_prev
    try:
        with open("/proc/stat") as f:
            vals = list(map(int, f.readline().split()[1:]))
    except OSError:
        return None
    idle, total = vals[3] + (vals[4] if len(vals) > 4 else 0), sum(vals[:8])
    prev, _cpu_prev = _cpu_prev, (idle, total)
    if not prev or total == prev[1]:
        return None
    return round(100 * (1 - (idle - prev[0]) / (total - prev[1])), 1)


def meminfo() -> dict:
    m = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                m[k] = int(v.split()[0]) * 1024
    except OSError:
        pass
    return m


def net_rates() -> tuple[float | None, float | None]:
    global _net_prev
    rx = tx = 0
    try:
        with open("/proc/net/dev") as f:
            for line in f.readlines()[2:]:
                iface, data = line.split(":", 1)
                iface = iface.strip()
                if iface == "lo" or iface.startswith(("docker", "br-", "veth")):
                    continue
                v = data.split()
                rx, tx = rx + int(v[0]), tx + int(v[8])
    except OSError:
        return None, None
    t, prev = time.time(), _net_prev
    _net_prev = (t, rx, tx)
    if not prev or t <= prev[0]:
        return None, None
    return round((rx - prev[1]) * 8 / 1000 / (t - prev[0]), 1), round((tx - prev[2]) * 8 / 1000 / (t - prev[0]), 1)


def containers() -> list[dict]:
    rc, out = run(dc("ps", "-a", "--format", "json"), timeout=30)
    rows = []
    if rc == 0 and out.strip():
        text = out.strip()
        try:
            rows = json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines() if x.startswith("{")]
        except ValueError:
            rows = []
    rc, out = run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], timeout=40)
    stats = {}
    for line in out.splitlines() if rc == 0 else []:
        try:
            d = json.loads(line)
            stats[d.get("Name")] = d
        except ValueError:
            pass
    res = []
    for r in rows:
        if r.get("Service") not in CONTAINERS:
            continue  # one-off containers such as `migrate`
        st = stats.get(r.get("Name"), {})
        res.append({"service": r.get("Service"), "name": r.get("Name"), "state": r.get("State"), "health": r.get("Health") or "",
                    "status": r.get("Status"), "image": r.get("Image"), "cpu": st.get("CPUPerc"), "mem": st.get("MemUsage"), "mem_pct": st.get("MemPerc")})
    return res


def services() -> dict:
    out = {}
    for s in ("nginx", "coturn", "docker", "fail2ban", "crmwala-ops"):
        rc, txt = run(["systemctl", "is-active", s], timeout=10)
        t = txt.strip().splitlines()[-1] if txt.strip() else ""
        out[s] = t if t in ("active", "inactive", "failed", "activating", "deactivating") else "unknown"
    rc, txt = run(["bash", "-c", "systemctl list-units --type=service --no-legend 'actions.runner.*' | awk '{print $3}' | head -1"], timeout=10)
    out["deploy_runner"] = {"active": "active", "failed": "failed"}.get(txt.strip(), "not installed" if rc == 0 and not txt.strip() else "unknown")
    return out


def slow_state() -> dict:
    """Things that are slow to measure, refreshed every 10 minutes."""
    d: dict = {}
    rc, out = run(["du", "-sb", os.path.join(DATA_DIR, "uploads")], timeout=300)
    d["uploads_bytes"] = int(out.split()[0]) if rc == 0 and out.split() and out.split()[0].isdigit() else None
    rc, out = run(["docker", "system", "df", "--format", "{{json .}}"], timeout=120)
    d["docker"] = [json.loads(x) for x in out.splitlines() if x.startswith("{")] if rc == 0 else []
    rc, out = run(["openssl", "x509", "-enddate", "-noout", "-in", CERT], timeout=10)
    if rc == 0 and "=" in out:
        try:
            end = dt.datetime.strptime(out.strip().split("=", 1)[1], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=dt.timezone.utc)
            d["cert"] = {"expires_at": end.isoformat(), "days_left": (end - dt.datetime.now(dt.timezone.utc)).days}
        except ValueError:
            d["cert"] = None
    else:
        d["cert"] = None
    rc, out = run(["bash", "-c", "apt-get -s upgrade 2>/dev/null | grep -c '^Inst' ; [ -f /var/run/reboot-required ] && echo reboot"], timeout=120)
    lines = out.split()
    d["updates"] = {"pending": int(lines[0]) if lines and lines[0].isdigit() else None, "reboot_required": "reboot" in lines}
    return d


def version() -> dict:
    git = ["git", "-c", f"safe.directory={REPO}", "-C", REPO]
    rc, out = run(git + ["log", "-1", "--format=%H%x1f%h%x1f%s%x1f%cI%x1f%an"], timeout=20)
    v: dict = {}
    if rc == 0 and out.count("\x1f") == 4:
        full, short, subject, when, author = out.strip().split("\x1f")
        v = {"commit": full, "short": short, "subject": subject, "committed_at": when, "author": author}
    rc, out = run(git + ["rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
    v["branch"] = out.strip() if rc == 0 else None
    owner = repo_owner()
    v["code_owner"], v["can_pull"] = owner, owner == "root"
    imgs = {}
    for i in ("api", "web", "admin"):
        rc, out = run(["docker", "image", "inspect", "--format", "{{.Created}}", f"crmwala/{i}:latest"], timeout=10)
        imgs[i] = out.strip() if rc == 0 else None
    v["images_built_at"] = imgs
    rc, _ = run(["docker", "image", "inspect", "crmwala/api:previous"], timeout=10)
    v["can_rollback"] = rc == 0
    return v


def backups_state() -> dict:
    files = []
    verified = read_json(VERIFIED, {}) or {}
    if os.path.isdir(BACKUPS):
        for n in sorted(os.listdir(BACKUPS), reverse=True):
            if DUMP_RE.match(n):
                st = os.stat(os.path.join(BACKUPS, n))
                files.append({"file": n, "size": st.st_size, "created_at": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat(timespec="seconds"),
                              "verified": verified.get(n)})
    remote = env_val("RCLONE_REMOTE")
    return {"files": files, "dir": BACKUPS, "offsite": {"configured": bool(remote), "remote": remote.split(":", 1)[0] + ":" if remote else None,
                                                         "rclone_installed": shutil.which("rclone") is not None}}


def last_job(action: str, ok_only: bool = False):
    best = None
    for n in os.listdir(JOBS):
        if not n.endswith(".json"):
            continue
        j = read_json(os.path.join(JOBS, n))
        if not j or j.get("action") != action or j.get("status") in ("queued", "running"):
            continue
        if ok_only and j.get("status") != "succeeded":
            continue
        if best is None or (j.get("finished_at") or "") > (best.get("finished_at") or ""):
            best = j
    return best


def alerts(st: dict) -> list[dict]:
    a = []

    def add(key, level, title, detail=""):
        a.append({"key": key, "level": level, "title": title, "detail": detail})

    h = st["host"]
    if h.get("disk_used_pct") is not None:
        if h["disk_used_pct"] >= 90:
            add("disk", "critical", f"Disk {h['disk_used_pct']}% full", "Clean up, delete old backups, or move uploads to R2.")
        elif h["disk_used_pct"] >= 80:
            add("disk", "warning", f"Disk {h['disk_used_pct']}% full", "Plan to move uploads to R2 or clean up.")
    if h.get("mem_available") is not None and h["mem_available"] < 300 * 2**20:
        add("memory", "critical", "Memory almost full", f"{h['mem_available'] // 2**20} MB free.")
    if (h.get("swap_used") or 0) > 1024 * 2**20:
        add("swap", "warning", "Using a lot of swap", "The server is short of memory; things will be slow. Consider KVM 2.")
    if h.get("load15") is not None and h["load15"] > 2 * (h.get("cpus") or 1):
        add("load", "warning", "CPU overloaded for 15 minutes", f"Load {h['load15']} on {h.get('cpus')} CPU.")
    by_svc = {c.get("service"): c for c in st["containers"]}
    if st["containers"]:
        for svc in CONTAINERS:
            c = by_svc.get(svc)
            if not c or c.get("state") != "running":
                add(f"container:{svc}", "critical", f"{svc} is not running", (c or {}).get("status") or "Container missing.")
            elif c.get("health") == "unhealthy":
                add(f"container:{svc}", "warning", f"{svc} is unhealthy", c.get("status") or "")
    for s, level in (("nginx", "critical"), ("docker", "critical"), ("coturn", "warning")):
        if st["services"].get(s) in ("inactive", "failed"):
            add(f"service:{s}", level, f"{s} is stopped", "Calls on strict networks fail without coturn." if s == "coturn" else "")
    cert = st.get("cert")
    if cert and cert.get("days_left") is not None:
        if cert["days_left"] < 7:
            add("cert", "critical", f"HTTPS certificate expires in {cert['days_left']} days", "Use Renew certificate.")
        elif cert["days_left"] < 20:
            add("cert", "warning", f"HTTPS certificate expires in {cert['days_left']} days", "Automatic renewal seems to be failing.")
    sched = st["settings"]
    lb = st.get("last_backup")
    if sched["backup_enabled"]:
        files = st["backups"]["files"]
        newest = files[0]["created_at"] if files else None
        if not newest:
            add("backup_none", "warning", "No database backup yet", "Use Back up now.")
        elif dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(newest) > dt.timedelta(hours=27):
            add("backup_old", "critical", "No backup in over a day", f"Newest is from {newest}.")
    if lb and lb.get("status") == "failed":
        add("backup_failed", "critical", "The last backup failed", "Open the task log on the Backups page.")
    lv = st.get("last_verify")
    if lv and lv.get("status") == "failed":
        add("verify_failed", "critical", "The last backup check failed", "A backup could not be restored. Open its log.")
    if not st["backups"]["offsite"]["configured"]:
        add("offsite", "warning", "Backups are only on this server", "Set RCLONE_REMOTE so a lost server doesn't lose your data.")
    if st["updates"].get("reboot_required"):
        add("reboot", "warning", "Ubuntu wants a restart", "Security updates were installed. Reboot at a quiet time.")
    return a


def collect() -> dict:
    global _slow, _slow_at
    if time.time() - _slow_at > 600:
        _slow, _slow_at = slow_state(), time.time()
    m = meminfo()
    du = shutil.disk_usage("/")
    try:
        with open("/proc/loadavg") as f:
            l1, l5, l15 = map(float, f.read().split()[:3])
    except OSError:
        l1 = l5 = l15 = None
    try:
        with open("/proc/uptime") as f:
            uptime = int(float(f.read().split()[0]))
    except OSError:
        uptime = None
    rx, tx = net_rates()
    host = {
        "hostname": os.uname().nodename, "os": _os_name(), "cpus": os.cpu_count(), "cpu_pct": cpu_percent(), "load1": l1, "load5": l5, "load15": l15,
        "mem_total": m.get("MemTotal"), "mem_available": m.get("MemAvailable"), "swap_total": m.get("SwapTotal"),
        "swap_used": (m.get("SwapTotal", 0) - m.get("SwapFree", 0)) if m else None,
        "disk_total": du.total, "disk_used": du.used, "disk_free": du.free, "disk_used_pct": round(100 * du.used / du.total, 1),
        "net_rx_kbps": rx, "net_tx_kbps": tx, "uptime_s": uptime, "time": now_iso(), "timezone": time.strftime("%Z"),
    }
    st = {"agent": {"heartbeat": now_iso(), "pid": os.getpid(), "busy": busy.is_set(), "queued": heavy_q.qsize()}, "host": host,
          "containers": containers(), "services": services(), "version": version(), "backups": backups_state(), "settings": settings(),
          "schedule_done": read_json(SCHEDULE, {}) or {}, "last_backup": last_job("backup"), "last_verify": last_job("verify_backup"),
          "last_cleanup": last_job("cleanup"), "log_sources": list(LOG_SOURCES), **_slow}
    st["alerts"] = alerts(st)
    return st


def _os_name() -> str:
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "Linux"


def append_metrics(st: dict) -> None:
    h = st["host"]
    mt = h.get("mem_total") or 1
    row = {"t": h["time"], "cpu": h.get("cpu_pct"), "load": h.get("load1"), "mem": round(100 * (1 - (h.get("mem_available") or 0) / mt), 1),
           "swap": round((h.get("swap_used") or 0) / 2**20), "disk": h.get("disk_used_pct"), "rx": h.get("net_rx_kbps"), "tx": h.get("net_tx_kbps")}
    with open(METRICS, "a") as f:
        f.write(json.dumps(row, separators=(",", ":")) + "\n")
    os.chmod(METRICS, 0o644)


def mark_interrupted() -> None:
    for n in os.listdir(JOBS):
        if n.endswith(".json"):
            p = os.path.join(JOBS, n)
            j = read_json(p)
            if j and j.get("status") in ("queued", "running"):
                j.update(status="failed", exit_code=125, finished_at=now_iso(), error="Interrupted: the server helper restarted")
                write_json(p, j)


def main() -> None:
    if os.geteuid() != 0:
        sys.exit("Run as root (systemd does this: crmwala-ops.service).")
    ensure_dirs()
    mark_interrupted()
    threading.Thread(target=heavy_worker, daemon=True).start()
    log(f"server helper started (data {DATA_DIR})")
    cpu_percent()
    net_rates()
    last_state = last_metric = last_sched = 0.0
    while True:
        try:
            read_requests()
            t = time.time()
            if t - last_state >= 30 or refresh.is_set():
                refresh.clear()
                st = collect()
                write_json(STATE, st)
                last_state = t
                if t - last_metric >= 60:
                    append_metrics(st)
                    last_metric = t
            if t - last_sched >= 60:
                run_schedule()
                tidy()
                last_sched = t
            # New code arrived with a deploy: restart into it once nothing is running.
            if not busy.is_set() and heavy_q.empty() and os.path.getmtime(os.path.abspath(__file__)) != SELF_MTIME:
                log("helper code changed; restarting into the new version")
                os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])
        except Exception:  # noqa: BLE001 - never die; systemd would restart us, but a loop error shouldn't need that
            log(traceback.format_exc())
        time.sleep(1)


if __name__ == "__main__":
    main()
