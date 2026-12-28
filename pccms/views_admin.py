"""System Admin area: dashboard, accounts, clinic access, password requests, security rules, audit trail, announcements, e-mail, backups, settings.
The Admin never sees claims or patient data (claims are only counted; audit details that may name a patient are hidden)."""
import csv
import io
import logging
import secrets
import sqlite3
import string

from flask import Blueprint, Response, abort, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from . import admin_tools as tools
from .core import (EMAIL_RE, PHONE_RE, SECURITY_RULES, USERNAME_RE, audit, csv_safe, flash_t, get_db, get_setting, like, login_required, now, page_arg, paginate,
                   password_problem, q, safe_next, security_rule, set_setting, to_id, today, valid_date)
from .mailer import queue_mail, send_pending, smtp_config
from .views_auth import decide_password_request, reset_status

bp = Blueprint("admin", __name__, url_prefix="/admin")
log = logging.getLogger("pccms.admin")
ROLES = ("claims_officer", "clinic_admin", "system_admin", "finance")
AUDIENCES = ("all", "clinic_admin", "claims_officer", "finance")
LAST_LOGIN = "(SELECT MAX(created_at) FROM audit_log WHERE action='login' AND user_id=u.id)"


@bp.before_request
@login_required("system_admin")
def _guard():
    pass


def _temp_password():
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(14))
        if not password_problem(pw):
            return pw


def _user(uid):
    u = q("""SELECT u.*, c.clinic_name, c.clinic_code FROM users u LEFT JOIN clinics c ON c.id=u.clinic_id WHERE u.id=?""", (uid,), one=True)
    if u is None:
        abort(404)
    return u


def _active_admins():
    return q("SELECT COUNT(*) n FROM users WHERE role='system_admin' AND is_active=1", one=True)["n"]


@bp.route("/")
def index():
    return redirect(url_for("admin.dashboard"))


def _csv(name, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([csv_safe(v) for v in row] for row in rows)
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=%s-%s.csv" % (name, today())})


@bp.route("/dashboard")
def dashboard():
    backups = tools.list_backups()
    failed_mail = q("SELECT COUNT(*) n FROM outbox WHERE status='failed'", one=True)["n"]
    return render_template("admin/dashboard.html", data=tools.dashboard_data(), locked=tools.locked_users(), waiting=tools.waiting_requests(),
                           failed_mail=failed_mail, backup_old=tools.backup_is_old(backups), last_backup=backups[0]["created"] if backups else None)


# ------------------------------------------------------------ users
def _user_filter():
    a = request.args
    s, role, st = a.get("s", "").strip()[:100], a.get("role", ""), a.get("status", "")
    where, args = ["1=1"], []
    if s:
        where.append("(u.username LIKE ? ESCAPE '\\' OR u.email LIKE ? ESCAPE '\\' OR c.clinic_name LIKE ? ESCAPE '\\')"); args += [like(s)] * 3
    if role in ROLES:
        where.append("u.role=?"); args.append(role)
    if st == "active":
        where.append("u.is_active=1")
    elif st == "inactive":
        where.append("u.is_active=0")
    elif st == "locked":
        where.append("u.locked_until > ?"); args.append(now())
    return " AND ".join(where), args


@bp.route("/users")
def users():
    w, args = _user_filter()
    pg = paginate(q(f"SELECT COUNT(*) n FROM users u LEFT JOIN clinics c ON c.id=u.clinic_id WHERE {w}", args, one=True)["n"], page_arg(), 25)
    rows = q(f"""SELECT u.*, c.clinic_name, c.clinic_code, {LAST_LOGIN} last_login FROM users u LEFT JOIN clinics c ON c.id=u.clinic_id WHERE {w}
                 ORDER BY u.role, u.username LIMIT ? OFFSET ?""", (*args, pg["per_page"], pg["offset"]))
    return render_template("admin/users.html", rows=rows, pg=pg, args=request.args, now=now())


@bp.route("/users/export")
def users_export():
    w, args = _user_filter()
    rows = q(f"""SELECT u.*, c.clinic_name, {LAST_LOGIN} last_login FROM users u LEFT JOIN clinics c ON c.id=u.clinic_id WHERE {w} ORDER BY u.role, u.username""", args)
    audit("user.export", detail="%d accounts" % len(rows))
    get_db().commit()
    return _csv("users", ["Username", "E-mail", "Role", "Clinic", "Status", "Last sign-in", "Created"],
                [(u["username"], u["email"], u["role"], u["clinic_name"] or "", tools.account_status(u), u["last_login"] or "", u["created_at"]) for u in rows])


def _form():
    f = request.form
    return {"role": f.get("role", ""), "clinic_id": f.get("clinic_id", ""), "username": f.get("username", "").strip()[:64], "email": f.get("email", "").strip()[:200],
            "pw_mode": "auto" if f.get("pw_mode") == "auto" else "manual", "password": f.get("password", "")[:128]}


def _check(f, errs, uid=0, new=True):
    if new and f["role"] not in ROLES:
        errs["role"] = "invalid_field"
    if new and f["role"] == "clinic_admin":
        if to_id(f["clinic_id"]) is None or q("SELECT 1 FROM clinics WHERE id=?", (to_id(f["clinic_id"]),), one=True) is None:
            errs["clinic_id"] = "err_required"
    if not USERNAME_RE.match(f["username"]):
        errs["username"] = "err_username"
    elif q("SELECT 1 FROM users WHERE username=? AND id!=?", (f["username"], uid), one=True):
        errs["username"] = "dup_username"
    if not EMAIL_RE.match(f["email"]):
        errs["email"] = "err_email"


@bp.route("/users/new", methods=["GET", "POST"])
def user_new():
    clinics = q("SELECT id, clinic_code, clinic_name FROM clinics ORDER BY clinic_code")
    role = request.args.get("role")
    f, errs = {"role": role if role in ROLES else "claims_officer", "clinic_id": request.args.get("clinic", ""), "pw_mode": "auto"}, {}
    if request.method == "POST":
        f = _form()
        _check(f, errs)
        if f["role"] == "clinic_admin" and "email" not in errs and q("SELECT 1 FROM users WHERE email=? COLLATE NOCASE AND role='clinic_admin'", (f["email"],), one=True):
            errs["email"] = "dup_email"
        password = f["password"]
        if f["pw_mode"] == "auto":
            password = _temp_password()
        elif password_problem(password):
            errs["password"] = "err_password"
        if errs:
            flash_t("invalid_field", "err")
        else:
            db = get_db()
            try:
                cid = to_id(f["clinic_id"]) if f["role"] == "clinic_admin" else None
                force = 1 if request.form.get("force_change") else 0
                cur = db.execute("INSERT INTO users(clinic_id,username,email,password_hash,role,force_password_change,created_at) VALUES (?,?,?,?,?,?,?)",
                                 (cid, f["username"], f["email"], generate_password_hash(password), f["role"], force, now()))
                audit("user.create", "user", cur.lastrowid, "%s (%s)" % (f["username"], f["role"]))
                rid = None
                if request.form.get("welcome"):
                    body = ("Welcome to PCCMS.\nUsername: %s\nYour initial password is given to you separately by the System Admin.\n%s"
                            % (f["username"], "You must change the password at first login." if force else ""))
                    rid = queue_mail(f["email"], "Your PCCMS account", body)
                db.commit()
            except sqlite3.IntegrityError:
                db.rollback()
                errs["username"] = "dup_username"
                return render_template("admin/user_form.html", f=f, errs=errs, edit=False, clinics=clinics)
            if rid:
                send_pending(rid, f["email"], "Your PCCMS account", body)
            return render_template("admin/user_created.html", username=f["username"], email=f["email"], role=f["role"], password=password, force=force, reset=False)
    return render_template("admin/user_form.html", f=f, errs=errs, edit=False, clinics=clinics)


@bp.route("/users/<id:uid>/edit", methods=["GET", "POST"])
def user_edit(uid):
    u = _user(uid)
    f, errs = {"role": u["role"], "username": u["username"], "email": u["email"]}, {}
    if request.method == "POST":
        f = _form()
        f["role"] = u["role"]
        _check(f, errs, uid, new=False)
        if u["role"] == "clinic_admin" and "email" not in errs and q("SELECT 1 FROM users WHERE email=? COLLATE NOCASE AND role='clinic_admin' AND id!=?", (f["email"], uid), one=True):
            errs["email"] = "dup_email"
        if errs:
            flash_t("invalid_field", "err")
        else:
            db = get_db()
            try:
                db.execute("UPDATE users SET username=?, email=? WHERE id=?", (f["username"], f["email"], uid))
                audit("user.update", "user", uid, f["username"])
                db.commit()
            except sqlite3.IntegrityError:
                db.rollback()
                errs["username"] = "dup_username"
                return render_template("admin/user_form.html", f=f, errs=errs, edit=True, u=u, clinics=[])
            flash_t("clinic_updated")
            return redirect(url_for("admin.users"))
    return render_template("admin/user_form.html", f=f, errs=errs, edit=True, u=u, clinics=[])


@bp.route("/users/<id:uid>/toggle", methods=["POST"])
def user_toggle(uid):
    u = _user(uid)
    if u["id"] == g.user["id"]:
        flash_t("admin_self", "err")
    elif u["is_active"] and u["role"] == "system_admin" and _active_admins() <= 1:
        flash_t("admin_last", "err")
    else:
        new = 0 if u["is_active"] else 1
        get_db().execute("UPDATE users SET is_active=?, failed_attempts=0, locked_until=NULL WHERE id=?", (new, uid))
        audit("user.activate" if new else "user.deactivate", "user", uid, u["username"])
        get_db().commit()
    return redirect(safe_next(request.form.get("next")) or url_for("admin.users"))


@bp.route("/users/<id:uid>/reset", methods=["POST"])
def user_reset(uid):
    u = _user(uid)
    if u["id"] == g.user["id"]:
        flash_t("admin_self", "err")
        return redirect(url_for("admin.users"))
    pw = _temp_password()
    db = get_db()
    db.execute("UPDATE users SET password_hash=?, force_password_change=1, failed_attempts=0, locked_until=NULL WHERE id=?", (generate_password_hash(pw), uid))
    db.execute("UPDATE password_requests SET status='rejected', decided_at=? WHERE user_id=? AND status IN ('pending','approved')", (now(), uid))
    audit("user.reset_password", "user", uid, u["username"])
    db.commit()
    return render_template("admin/user_created.html", username=u["username"], email=u["email"], role=u["role"], password=pw, force=1, reset=True)


@bp.route("/users/<id:uid>/unlock", methods=["POST"])
def user_unlock(uid):
    u = _user(uid)
    get_db().execute("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE id=?", (uid,))
    audit("user.unlock", "user", uid, u["username"])
    get_db().commit()
    flash_t("unlocked", name=u["username"])
    return redirect(safe_next(request.form.get("next")) or url_for("admin.users"))


# ------------------------------------------------------------ clinic access, password requests, roles
@bp.route("/clinics")
def clinic_access():
    rows = q(f"""SELECT c.id, c.clinic_code, c.clinic_name, c.city_province, c.status clinic_status, u.id uid, u.username, u.is_active, u.locked_until, {LAST_LOGIN} last_login
                 FROM clinics c LEFT JOIN users u ON u.clinic_id=c.id ORDER BY c.clinic_code, u.username""")
    return render_template("admin/clinics.html", rows=rows, now=now())


@bp.route("/requests")
def requests():
    pg = paginate(q("SELECT COUNT(*) n FROM password_requests", one=True)["n"], page_arg(), 25)
    rows = q("""SELECT p.*, u.username, c.clinic_name, c.contact_name, c.contact_phone, d.username decided_name FROM password_requests p JOIN users u ON u.id=p.user_id
                LEFT JOIN clinics c ON c.id=u.clinic_id LEFT JOIN users d ON d.id=p.decided_by ORDER BY p.status='pending' DESC, p.id DESC LIMIT ? OFFSET ?""",
             (pg["per_page"], pg["offset"]))
    return render_template("admin/requests.html", rows=[(r, reset_status(r)) for r in rows], pg=pg)


@bp.route("/requests/<id:rid>/<decision>", methods=["POST"])
def request_decision(rid, decision):
    decide_password_request(rid, decision)
    return redirect(url_for("admin.requests"))


@bp.route("/roles")
def roles():
    return render_template("admin/roles.html")


# ------------------------------------------------------------ security
@bp.route("/security", methods=["GET", "POST"])
def security():
    values = {k: security_rule(k) for k in SECURITY_RULES}
    errs = {}
    if request.method == "POST":
        new = {k: to_id(request.form.get(k)) for k in SECURITY_RULES}
        errs = {k: True for k, (_, low, high) in SECURITY_RULES.items() if new[k] is None or not low <= new[k] <= high}
        if errs:
            values = {k: request.form.get(k, "")[:10] for k in SECURITY_RULES}
            flash_t("invalid_field", "err")
        else:
            for k, v in new.items():
                set_setting(k, v)
            audit("settings.security", detail=", ".join("%s=%d" % kv for kv in new.items()))
            get_db().commit()
            flash_t("rules_saved")
            return redirect(url_for("admin.security"))
    failed = q("""SELECT a.created_at, a.detail, a.ip, a.action, a.entity_id FROM audit_log a WHERE a.action IN ('login.failed','login.locked') ORDER BY a.id DESC LIMIT 20""")
    return render_template("admin/security.html", rules=SECURITY_RULES, values=values, errs=errs, locked=tools.locked_users(), failed=failed)


# ------------------------------------------------------------ announcements
@bp.route("/announcements", methods=["GET", "POST"])
def news():
    f, errs = {"audience": "all"}, {}
    if request.method == "POST":
        f = {"message": request.form.get("message", "").strip(), "audience": request.form.get("audience", ""), "show_until": request.form.get("show_until", "")}
        if not 3 <= len(f["message"]) <= 300:
            errs["message"] = "err_announcement"
        if f["audience"] not in AUDIENCES:
            errs["audience"] = "invalid_field"
        if not valid_date(f["show_until"]) or f["show_until"] < today():
            errs["show_until"] = "err_until"
        if errs:
            flash_t("invalid_field", "err")
        else:
            cur = get_db().execute("INSERT INTO announcements(message,audience,show_until,created_by,created_at) VALUES (?,?,?,?,?)",
                                   (f["message"], f["audience"], f["show_until"], g.user["id"], now()))
            audit("announcement.publish", "announcement", cur.lastrowid, f["message"][:150])
            get_db().commit()
            flash_t("announcement_published")
            return redirect(url_for("admin.news"))
    rows = q("SELECT a.*, u.username FROM announcements a LEFT JOIN users u ON u.id=a.created_by ORDER BY a.id DESC LIMIT 50")
    return render_template("admin/news.html", rows=rows, f=f, errs=errs, audiences=AUDIENCES)


@bp.route("/announcements/<id:aid>/stop", methods=["POST"])
def news_stop(aid):
    if get_db().execute("UPDATE announcements SET is_active=0 WHERE id=? AND is_active=1", (aid,)).rowcount:
        audit("announcement.stop", "announcement", aid)
        get_db().commit()
        flash_t("announcement_stopped")
    return redirect(url_for("admin.news"))


# ------------------------------------------------------------ e-mail (the text is never shown: it can contain a password-reset link)
@bp.route("/mail")
def mail():
    st = request.args.get("status", "")
    st = st if st in ("saved", "queued", "sent", "failed") else ""
    pg = paginate(q("SELECT COUNT(*) n FROM outbox WHERE ?='' OR status=?", (st, st), one=True)["n"], page_arg(), 25)
    rows = q("SELECT id, to_email, subject, created_at, sent_at, status, error FROM outbox WHERE ?='' OR status=? ORDER BY id DESC LIMIT ? OFFSET ?",
             (st, st, pg["per_page"], pg["offset"]))
    return render_template("admin/mail.html", rows=rows, pg=pg, args=request.args, smtp=smtp_config() is not None)


@bp.route("/mail/<id:mid>/resend", methods=["POST"])
def mail_resend(mid):
    m = q("SELECT * FROM outbox WHERE id=?", (mid,), one=True)
    if m is None:
        abort(404)
    if smtp_config() is None:
        flash_t("mail_not_setup", "err")
    elif get_db().execute("UPDATE outbox SET status='queued', error=NULL WHERE id=? AND status IN ('failed','saved')", (mid,)).rowcount:
        audit("mail.resend", "outbox", mid, m["to_email"])
        get_db().commit()
        send_pending(mid, m["to_email"], m["subject"], m["body"])
        flash_t("mail_resent")
    return redirect(url_for("admin.mail"))


# ------------------------------------------------------------ backup and health
@bp.route("/health")
def health():
    backups = tools.list_backups()
    return render_template("admin/health.html", h=tools.health(), backups=backups, backup_old=tools.backup_is_old(backups), size=tools.file_size)


@bp.route("/backup", methods=["POST"])
def backup():
    try:
        name = tools.create_backup()
    except (OSError, sqlite3.Error) as e:
        log.exception("Backup failed")
        audit("backup.failed", detail=type(e).__name__)
        flash_t("backup_failed", "err")
    else:
        audit("backup.create", detail=name)
        flash_t("backup_done")
    get_db().commit()
    return redirect(safe_next(request.form.get("next")) or url_for("admin.health"))


# ------------------------------------------------------------ company settings
@bp.route("/settings", methods=["GET", "POST"])
def settings():
    keys = ("company_name", "hotline", "address")
    f, errs = {k: get_setting(k) for k in keys}, {}
    if request.method == "POST":
        f = {k: request.form.get(k, "").strip() for k in keys}
        errs = {k: "err_required" if not f[k] else "err_too_long" for k in keys if not 1 <= len(f[k]) <= 200}
        if "hotline" not in errs and not PHONE_RE.match(f["hotline"]):
            errs["hotline"] = "err_phone"
        if errs:
            flash_t("invalid_field", "err")
        else:
            for k in keys:
                set_setting(k, f[k])
            audit("settings.company", detail=f["company_name"])
            get_db().commit()
            flash_t("settings_saved")
            return redirect(url_for("admin.settings"))
    return render_template("admin/settings.html", f=f, errs=errs)


# ------------------------------------------------------------ audit trail
AUDIT_AREAS = {"signin": ("login*", "logout", "password*"), "accounts": ("user.*", "clinic.*"), "claims": ("claim*", "batch*", "file.*", "card.*", "finance.*", "analysis.*"),
               "system": ("settings.*", "announcement.*", "mail.*", "backup.*")}
# Only these details are shown to (and searchable by) the Admin. Everything else may contain a patient name, a diagnosis or a file name.
SAFE_DETAIL = "(" + " OR ".join("a.action GLOB '%s'" % p for k in ("signin", "accounts", "system") for p in AUDIT_AREAS[k]) + ")"


def _audit_filter():
    a = request.args
    where, args = ["1=1"], []
    s = a.get("s", "").strip()[:100]
    if s:
        where.append(f"(u.username LIKE ? ESCAPE '\\' OR a.action LIKE ? ESCAPE '\\' OR ({SAFE_DETAIL} AND a.detail LIKE ? ESCAPE '\\'))")
        args += [like(s)] * 3
    if a.get("area") in AUDIT_AREAS:
        pats = AUDIT_AREAS[a["area"]]
        where.append("(" + " OR ".join(["a.action GLOB ?"] * len(pats)) + ")"); args += pats
    if valid_date(a.get("from")):
        where.append("a.created_at>=?"); args.append(a["from"])
    if valid_date(a.get("to")):
        where.append("a.created_at<=?"); args.append(a["to"] + " 23:59:59")
    return " AND ".join(where), args


AUDIT_SELECT = f"""SELECT a.id, a.created_at, a.action, a.entity, a.entity_id, a.ip, u.username, CASE WHEN {SAFE_DETAIL} THEN a.detail END detail,
                   (a.detail IS NOT NULL AND a.detail!='' AND NOT {SAFE_DETAIL}) hidden FROM audit_log a LEFT JOIN users u ON u.id=a.user_id"""


@bp.route("/audit")
def audit_trail():
    w, args = _audit_filter()
    pg = paginate(q(f"SELECT COUNT(*) n FROM audit_log a LEFT JOIN users u ON u.id=a.user_id WHERE {w}", args, one=True)["n"], page_arg(), 30)
    rows = q(f"{AUDIT_SELECT} WHERE {w} ORDER BY a.id DESC LIMIT ? OFFSET ?", (*args, pg["per_page"], pg["offset"]))
    return render_template("admin/audit.html", rows=rows, pg=pg, args=request.args, areas=AUDIT_AREAS)


@bp.route("/audit/export")
def audit_export():
    w, args = _audit_filter()
    rows = q(f"{AUDIT_SELECT} WHERE {w} ORDER BY a.id DESC LIMIT 50000", args)
    audit("user.audit_export", detail="%d rows" % len(rows))
    get_db().commit()
    return _csv("audit", ["Time", "User", "Action", "Detail", "Record", "IP"],
                [(r["created_at"], r["username"] or "", r["action"], "(hidden)" if r["hidden"] else r["detail"] or "",
                  "%s #%s" % (r["entity"], r["entity_id"]) if r["entity"] else "", r["ip"] or "") for r in rows])
