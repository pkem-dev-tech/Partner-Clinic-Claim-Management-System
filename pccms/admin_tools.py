"""System Admin helpers: dashboard data, open tasks, health check and backups.
Nothing here returns patient names, diagnoses or amounts: claims are only counted per clinic, day and status."""
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

from .core import TZ, fdatetime, now, q, today
from .mailer import smtp_config
from .views_auth import reset_status

HISTORY_DAYS = 365
BACKUP_MAX_AGE_DAYS = 7


def account_status(u):
    if not u["is_active"]:
        return "inactive"
    return "locked" if u["locked_until"] and u["locked_until"] > now() else "active"


def dashboard_data():
    """Everything the report needs, already grouped, so the browser can filter without asking the server again."""
    start = (datetime.now(TZ) - timedelta(days=HISTORY_DAYS - 1)).strftime("%Y-%m-%d")
    users = q("SELECT id, username, role, clinic_id, is_active, locked_until FROM users ORDER BY username")
    # A failed sign-in has no signed-in user; the account that was tried is stored in entity_id (empty for an unknown name).
    events = q("""SELECT substr(created_at,1,10) d, CASE WHEN action IN ('login.failed','login.locked') THEN entity_id ELSE user_id END u,
                         CASE WHEN action='login' THEN 'in' WHEN action IN ('login.failed','login.locked') THEN 'fail' ELSE 'act' END k, COUNT(*) n
                  FROM audit_log WHERE created_at>=? AND action!='logout' GROUP BY d, u, k""", (start,))
    claims = q("SELECT substr(created_at,1,10) d, clinic_id c, status s, COUNT(*) n FROM claims WHERE created_at>=? GROUP BY d, c, s", (start,))
    return {
        "today": today(), "start": start,
        "clinics": [{"id": r["id"], "name": r["clinic_name"]} for r in q("SELECT id, clinic_name FROM clinics ORDER BY clinic_name")],
        "users": [{"id": u["id"], "name": u["username"], "role": u["role"], "clinic": u["clinic_id"], "status": account_status(u)} for u in users],
        "events": [[r["d"], r["u"], r["k"], r["n"]] for r in events],
        "claims": [[r["d"], r["c"], r["s"], r["n"]] for r in claims],
        "waiting": [{"name": r["username"], "clinic": r["clinic_name"] or "", "asked": fdatetime(r["created_at"])} for r in waiting_requests()],
    }


def waiting_requests():
    rows = q("""SELECT p.*, u.username, u.email, c.clinic_name, c.contact_name, c.contact_phone FROM password_requests p JOIN users u ON u.id=p.user_id
                LEFT JOIN clinics c ON c.id=u.clinic_id WHERE p.status='pending' ORDER BY p.id""")
    return [r for r in rows if reset_status(r) == "pending"]


def locked_users():
    return q("""SELECT u.id, u.username, u.locked_until, c.clinic_name FROM users u LEFT JOIN clinics c ON c.id=u.clinic_id
                WHERE u.is_active=1 AND u.locked_until>? ORDER BY u.locked_until""", (now(),))


# ---------------------------------------------------------------- backups
def backup_dir():
    return Path(current_app.config["DATABASE"]).parent / "backups"


def list_backups():
    d = backup_dir()
    files = sorted(d.glob("pccms-*.zip"), reverse=True) if d.is_dir() else []
    return [{"name": f.name, "size": f.stat().st_size, "created": datetime.fromtimestamp(f.stat().st_mtime, TZ).strftime("%Y-%m-%d %H:%M:%S")} for f in files]


def backup_is_old(backups):
    limit = (datetime.now(TZ) - timedelta(days=BACKUP_MAX_AGE_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    return not backups or backups[0]["created"] < limit


def create_backup():
    """One zip with both databases (SQLite's own backup, safe while people work) and the uploaded files. Existing backups are never replaced.
    The file stays on the server: it holds medical data, which the System Admin may not read."""
    d = backup_dir()
    d.mkdir(mode=0o700, exist_ok=True)
    target = d / ("pccms-%s.zip" % datetime.now(TZ).strftime("%Y%m%d-%H%M%S"))
    if target.exists():
        raise FileExistsError(target.name)
    tmp = Path(tempfile.mkdtemp(prefix="tmp-", dir=d))
    try:
        part = tmp / "backup.zip"
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            for path, name in ((current_app.config["DATABASE"], "pccms.sqlite3"), (current_app.config["MAIN_DATABASE"], "main_insurance.sqlite3")):
                if not os.path.exists(path):
                    continue
                src, dst = sqlite3.connect(path, timeout=15), sqlite3.connect(tmp / name)
                try:
                    src.backup(dst)
                    if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise sqlite3.DatabaseError("the copy of %s is damaged" % name)
                finally:
                    src.close()
                    dst.close()
                z.write(tmp / name, name)
            uploads = Path(current_app.config["UPLOAD_DIR"])
            for f in sorted(uploads.rglob("*")):
                if f.is_file():
                    z.write(f, "uploads/%s" % f.relative_to(uploads))
        part.chmod(0o600)
        os.replace(part, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return target.name


# ---------------------------------------------------------------- health
def _database_ok(path):
    try:
        con = sqlite3.connect("file:%s?mode=ro" % Path(path).as_posix(), uri=True, timeout=5)
        try:
            return con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except sqlite3.Error:
        return False


def health():
    cfg = current_app.config
    files = [f for f in Path(cfg["UPLOAD_DIR"]).rglob("*") if f.is_file()]
    return {
        "db_ok": _database_ok(cfg["DATABASE"]), "db_size": os.path.getsize(cfg["DATABASE"]),
        "main_ok": _database_ok(cfg["MAIN_DATABASE"]), "files": len(files), "files_size": sum(f.stat().st_size for f in files),
        "disk_free": shutil.disk_usage(Path(cfg["DATABASE"]).parent).free, "smtp": smtp_config() is not None,
    }


def file_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1024
