"""System Admin tools (v17): dashboard, unlock, password requests, security rules, announcements, e-mail, backups, settings, audit privacy."""
import html
import json
import re
import sqlite3
import zipfile
from pathlib import Path

import pytest

from pccms.core import now, today
from pccms.db import DEMO_CLINIC_PASSWORD, DEMO_FINANCE, DEMO_OFFICER, init_db
from test_flow import _db, app, claim_data, login, post
from test_v15 import _admin

PAGES = ("dashboard", "users", "users/new", "clinics", "requests", "roles", "security", "audit", "health", "announcements", "mail", "settings")


def text(client, url):
    r = client.get(url)
    assert r.status_code == 200, url
    return r.get_data(as_text=True)


def report(client):
    return json.loads(html.unescape(re.search(r"data-json='([^']*)'", text(client, "/admin/dashboard")).group(1)))


def clinic(app, name="sunrise"):
    c = app.test_client(); login(c, name, DEMO_CLINIC_PASSWORD); return c


def ask_reset(app, email="sunrise@example.com"):
    post(app.test_client(), "/forgot", {"email": email}, "/forgot")
    return _db(app).execute("SELECT * FROM password_requests ORDER BY id DESC").fetchone()


@pytest.mark.parametrize("lang", ["en", "km"])
def test_every_page_opens_and_is_translated(app, lang):
    a = _admin(app); a.get("/lang/%s" % lang)
    for p in PAGES:
        body = re.sub(r"data-(json|labels)='[^']*'", "", text(a, "/admin/" + p))
        assert not re.search(r">\s*(nav|todo|bi|grp|can|h|m|area|aud)_[a-z_]+\s*<", body), p


def test_only_the_admin_can_use_the_admin_pages(app):
    f, o = app.test_client(), app.test_client()
    login(f, *DEMO_FINANCE); login(o, *DEMO_OFFICER)
    for c in (f, o, clinic(app)):
        for p in PAGES + ("users/export", "audit/export"):
            assert c.get("/admin/" + p).status_code == 403, p
        assert post(c, "/admin/backup", {}, "/change-password").status_code == 403
    assert not (Path(app.config["DATABASE"]).parent / "backups").exists()
    assert _admin(app).post("/admin/backup").status_code == 400                       # no CSRF token


def test_report_counts_match_the_database_and_hold_no_patient_data(app):
    a = _admin(app)
    post(app.test_client(), "/login", {"username": "sunrise", "password": "wrong"}, "/login")
    post(app.test_client(), "/login", {"username": "nobody", "password": "wrong"}, "/login")
    d, db = report(a), _db(app)
    assert sum(r[3] for r in d["claims"]) == db.execute("SELECT COUNT(*) FROM claims WHERE created_at>=?", (d["start"],)).fetchone()[0] > 0
    uid = db.execute("SELECT id FROM users WHERE username='sunrise'").fetchone()[0]
    assert sorted([r[1] for r in d["events"] if r[2] == "fail"], key=str) == sorted([uid, None], key=str)
    assert sum(r[3] for r in d["events"] if r[2] == "in") == 1
    page = text(a, "/admin/dashboard")
    for r in db.execute("SELECT DISTINCT patient_name, claim_no FROM claims"):
        assert r["patient_name"] not in page and r["claim_no"] not in page


def test_locked_account_is_listed_and_can_be_unlocked(app):
    a = _admin(app)
    for _ in range(5):
        login(app.test_client(), "sunrise", "wrong")
    assert "sunrise is locked" in text(a, "/admin/dashboard") and [u["status"] for u in report(a)["users"] if u["name"] == "sunrise"] == ["locked"]
    uid = _db(app).execute("SELECT id FROM users WHERE username='sunrise'").fetchone()[0]
    post(a, "/admin/users/%d/unlock" % uid, {}, "/admin/users")
    assert login(app.test_client(), "sunrise", DEMO_CLINIC_PASSWORD).status_code == 302


def test_admin_decides_password_request_once(app):
    a, req = _admin(app), ask_reset(app)
    assert "sunrise asks for a new password" in text(a, "/admin/dashboard") and req["token"] not in text(a, "/admin/requests")
    post(a, "/admin/requests/%d/approve" % req["id"], {}, "/admin/requests")
    post(a, "/admin/requests/%d/reject" % req["id"], {}, "/admin/requests")             # too late: already approved
    row = _db(app).execute("SELECT p.status, u.username FROM password_requests p JOIN users u ON u.id=p.decided_by WHERE p.id=?", (req["id"],)).fetchone()
    assert tuple(row) == ("approved", "adm")
    assert post(a, "/admin/requests/%d/other" % req["id"], {}, "/admin/requests").status_code == 404
    r = post(app.test_client(), "/forgot/" + req["token"], {"new": "Fresh@2026", "confirm": "Fresh@2026"}, "/forgot/" + req["token"])
    assert r.status_code == 302 and login(app.test_client(), "sunrise", "Fresh@2026").status_code == 302


def test_security_rules_are_checked_and_used(app):
    a = _admin(app)
    good = {"max_failed_logins": "3", "lock_minutes": "30", "min_password_length": "12"}
    for bad in ({"max_failed_logins": "0"}, {"lock_minutes": "²"}, {"min_password_length": "99"}, {"lock_minutes": ""}):
        assert post(a, "/admin/security", dict(good, **bad), "/admin/security").status_code == 200
    assert not _db(app).execute("SELECT 1 FROM settings WHERE key='lock_minutes'").fetchone()
    assert post(a, "/admin/security", good, "/admin/security").status_code == 302
    new = {"role": "finance", "username": "fin2", "email": "f2@x.com", "pw_mode": "manual", "password": "Short@123"}
    assert "12+ characters" in post(a, "/admin/users/new", new, "/admin/users/new").get_data(as_text=True)
    for _ in range(3):
        login(app.test_client(), "sunrise", "wrong")
    until = _db(app).execute("SELECT locked_until FROM users WHERE username='sunrise'").fetchone()[0]
    assert until and until > now()
    assert login(app.test_client(), "riverside", DEMO_CLINIC_PASSWORD).status_code == 302   # an existing 11-character password still works


def test_announcement_reaches_only_its_role_until_it_is_stopped(app):
    a, c = _admin(app), clinic(app)
    f = app.test_client(); login(f, *DEMO_FINANCE)
    msg = "<b>Office closed</b> tomorrow"
    assert post(a, "/admin/announcements", {"message": msg, "audience": "clinic_admin", "show_until": "2020-01-01"}, "/admin/announcements").status_code == 200
    assert post(a, "/admin/announcements", {"message": msg, "audience": "clinic_admin", "show_until": today()}, "/admin/announcements").status_code == 302
    assert "&lt;b&gt;Office closed" in text(c, "/clinic/tracking") and "Office closed" not in text(f, "/finance/")
    aid = _db(app).execute("SELECT id FROM announcements").fetchone()[0]
    post(a, "/admin/announcements/%d/stop" % aid, {}, "/admin/announcements")
    assert "Office closed" not in text(c, "/clinic/tracking") and _db(app).execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 1


def test_mail_page_hides_the_text_and_resends(app, monkeypatch):
    a, req = _admin(app), ask_reset(app)
    assert req["token"] in _db(app).execute("SELECT body FROM outbox").fetchone()[0] and req["token"] not in text(a, "/admin/mail")
    mid = _db(app).execute("SELECT id FROM outbox").fetchone()[0]
    sent = []
    monkeypatch.setattr("pccms.views_admin.send_pending", lambda *x: sent.append(x[0]))
    post(a, "/admin/mail/%d/resend" % mid, {}, "/admin/mail")
    assert not sent                                                                     # no mail server: nothing is sent, nothing changes
    monkeypatch.setenv("PCCMS_SMTP_HOST", "mail.invalid")
    post(a, "/admin/mail/%d/resend" % mid, {}, "/admin/mail"); post(a, "/admin/mail/%d/resend" % mid, {}, "/admin/mail")
    assert sent == [mid]                                                                # a second press does not send it twice


def test_backup_holds_databases_and_files_but_not_the_secret_key(app):
    a = _admin(app)
    Path(app.config["UPLOAD_DIR"], "x.pdf").write_bytes(b"%PDF-1")
    assert "no recent backup" in text(a, "/admin/dashboard")
    post(a, "/admin/backup", {}, "/admin/health")
    folder = Path(app.config["DATABASE"]).parent / "backups"
    files = list(folder.iterdir())
    assert len(files) == 1 and files[0].stat().st_mode & 0o077 == 0
    with zipfile.ZipFile(files[0]) as z:
        assert sorted(z.namelist()) == ["main_insurance.sqlite3", "pccms.sqlite3", "uploads/x.pdf"]
        z.extract("pccms.sqlite3", folder / "check")
    n = "SELECT COUNT(*) FROM claims"
    assert sqlite3.connect(folder / "check" / "pccms.sqlite3").execute(n).fetchone()[0] == _db(app).execute(n).fetchone()[0]
    assert "no recent backup" not in text(a, "/admin/dashboard") and files[0].name in text(a, "/admin/health")


def test_failed_backup_leaves_nothing_behind(app, monkeypatch):
    a = _admin(app)
    monkeypatch.setattr("pccms.admin_tools.os.replace", lambda *x: (_ for _ in ()).throw(OSError("disk full")))
    assert post(a, "/admin/backup", {}, "/admin/health").status_code == 302
    assert list((Path(app.config["DATABASE"]).parent / "backups").iterdir()) == [] and "was not created" in text(a, "/admin/health")


def test_company_settings_show_on_the_sign_in_page(app):
    a = _admin(app)
    assert post(a, "/admin/settings", {"company_name": "", "hotline": "abc", "address": "x"}, "/admin/settings").status_code == 200
    assert post(a, "/admin/settings", {"company_name": "New Name PLC", "hotline": "+855 12 345 678", "address": "Street 1"}, "/admin/settings").status_code == 302
    assert "+855 12 345 678" in text(app.test_client(), "/login")


def test_audit_trail_hides_and_does_not_search_patient_details(app):
    c = clinic(app)
    assert post(c, "/clinic/patients/new", claim_data(c), "/clinic/tracking").status_code == 302
    name = _db(app).execute("SELECT detail FROM audit_log WHERE action='claim.create' ORDER BY id DESC").fetchone()[0]
    a = _admin(app)
    for url in ("/admin/audit", "/admin/audit/export", "/admin/audit?area=claims"):
        body = text(a, url)
        assert "claim.create" in body and name not in body
    assert "claim.create" not in text(a, "/admin/audit?s=" + name)                      # searching must not reveal a match either
    assert "claim.create" not in text(a, "/admin/audit?area=signin") and "claim.create" not in text(a, "/admin/audit?to=2020-01-01")
    o = app.test_client(); login(o, *DEMO_OFFICER)
    assert name in text(o, "/officer/audit")                                            # the officer still sees it


def test_users_csv_and_add_login_link(app):
    a = _admin(app)
    csv = text(a, "/admin/users/export?role=clinic_admin")
    assert "sunrise" in csv and "officer" not in csv and "pbkdf2" not in csv and "scrypt" not in csv
    cid = _db(app).execute("SELECT id FROM clinics").fetchone()[0]
    assert 'value="%d" selected' % cid in text(a, "/admin/users/new?role=clinic_admin&clinic=%d" % cid)


def test_upgrade_adds_the_table_and_keeps_every_row(app):
    db = _db(app)
    db.execute("DROP TABLE announcements"); db.commit()
    tables = ("users", "clinics", "claims", "claim_trackings", "audit_log", "settings")
    before = [db.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in tables]
    init_db(app.config["DATABASE"]).close()
    assert [db.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in tables] == before
    assert db.execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 0
