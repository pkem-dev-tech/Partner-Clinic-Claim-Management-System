# Changelog

Newest first. "Upgrade" notes say what to do with an existing database; `flask init-db` migrates older databases automatically unless stated otherwise.

## v17 — System Admin rebuild
* New admin **Dashboard**: a to-do list (locked accounts, password requests, failed e-mails, old backup) and an interactive report in the style of BI Desktop (one page with cards, dropdown filters, visuals that filter each other, focus mode, show as table). It shows counts only, never patient data or amounts.
* New pages: Clinic access, Password requests (the Claims Officer can still decide too), Roles and access, Security, Announcements, E-mail, Backup and health, Company settings.
* Users: last sign-in, unlock, CSV. Audit trail: filters, CSV; details that may name a patient are now hidden from the System Admin (the officer still sees them).
* Sign-in rules (wrong passwords, lock time, password length) can be changed by the admin. Defaults are the same as before.
* The hotline is shown on the sign-in page; address and hotline are printed on slips.
* Side menu (all roles): an icon for every item, a highlight that glides to the open page, and an icons-only mode with name labels instead of a hidden menu. Motion is off when the device asks for reduced motion.
* Top bar: language switch with the UK and Cambodia flags, sun / moon theme switch, bell icon, user menu with role. The sign-in page uses the same switches.
* After sign-in the admin now lands on the Dashboard instead of Users.
* Upgrade: automatic. One new table (`announcements`) and one index are added; no existing row is changed.

## v16 — code review and documentation pass
* Removed dead code: unused imports in 7 modules, 49 unused UI text keys (and 2 duplicated keys, the obsolete `Outstanding` / `Payment Done` texts), 6 unused CSS rules.
* New test: upgrade from a pre-Finance database (`Outstanding` / `PaymentDone` become `Received` / `BringFromFinance`). The suite now has 143 tests.
* Rewrote `README.md` and the whole `docs/` folder for the current system (8-status Finance workflow, four roles, first-time start with no data). Old screenshots and QA files were replaced or archived (`docs/archive/`).
* New fresh screenshots of every role (`docs/screenshots/`) and the database diagrams (`docs/erd/PCCMS_ERD_A4_landscape.pdf`).
* Known leftovers kept on purpose (see `docs/DATABASE.md`): legacy claim columns `reg_*` and `company_claim_*` from the removed "officer registers a claim number" feature, and three clinic JSON endpoints that the current screens no longer call (`/clinic/verify-card`, `/clinic/lookup/insureds/<id>`, `/clinic/lookup/beneficiaries/<id>`); tests still cover them.

## v15 — review pass
* Security / bugs, each with a test in `tests/test_v15.py`: open redirect through `next` (`/\evil.com`) fixed with `core.safe_next`; `str.isdigit()` accepted characters such as `²` that `int()` rejects, causing HTTP 500 (now `core.to_id`); malformed `?year=` handled the same everywhere on the Officer dashboard; Tracking redirect after an expired policy pre-fills the insured name.
* Removed ~90 lines of dead JavaScript (an old Tracking widget).
* UI: wide tables scroll sideways on phones, sticky table headers, visible keyboard focus, 16 px form fields on mobile, larger tap targets, reduced-motion support.

## v14 — Add buttons
* Officer and Finance lists use an **Add** button per row and an *Added records* list instead of tick boxes (the clinic pages already did). Action buttons stay disabled until something is added.

## v13 — Finance Insurance workflow
* Status chain extended to eight statuses: Pending → Send → Received → Reject | Bring To Acc → Settle → Bring from finance → Paid.
* New role **Finance**: To settle / Settled pages, settle date, payment method (Cheque, E-payment ABA Bank USD, Bank transfer USD, Cash), cheque number or transaction reference, one payment for many claims, CSV export. Finance never sees medical details.
* **Deductions**: the officer sets the payable amount and a reason while a claim is Received; the clinic Confirms or Disputes; Bring To Acc waits for the confirmation.
* **Document requests**: the officer asks, the clinic uploads; Bring To Acc waits while a request is open.
* **Reject** can be edited and resubmitted: same claim number, back to Pending, history kept.
* Clinic notifications for Received, Reject, deduction, document request and payment ready.
* Upgrade: old `PaymentDone` becomes `BringFromFinance`, old `Outstanding` becomes `Received`; the demo seed adds the `finance` user.

## v12 — System Admin
* Role `system_admin`: create users (officer, clinic login, admin), edit, switch on/off, reset password (temporary password shown once, change forced at next login), read the audit trail. Cannot open claims. An admin cannot switch off or reset their own account; the last active admin cannot be switched off.
* First admin: `flask create-admin`.

## v11 — e-mail
* `mailer.py` sends real e-mail through SMTP (`PCCMS_SMTP_*`) for password-reset events and the clinic welcome message; every message is also kept in the `outbox` table (saved / queued / sent / failed). A mail error never breaks a page; no e-mail contains a password.

## v10 — Data Analysis replaces Reports
* The clinic Reports page was merged into **Data Analysis**: filters (period, date basis, status, claim code, name), statistics table, charts, record list and **Download Excel** (`openpyxl`).
* Clinic notifications (bell + page) in the new `clinic_notifications` table.

## v9 — new status flow, simplified main database
* Status flow Pending → Send → Received → Payment Done / Reject → Paid (replaced in v13).
* Main database: insured = policy holder only; beneficiaries = patients. Tracking can search by insured, beneficiary or both. The officer no longer generates a claim number.

## v7 — policy numbers and plans
* Tracking chooses the insured first; admit-date check on the New Record form; policy types Healthcare (CHC), International Healthcare (IHC), Personal Accident (PA), Workman (WM); policy number format `<CHC|IHC|PA|WM>/PPI/<C|CRn>-<digits>`; plans Standard / Executive / Premium / Platinum Care; many files can be uploaded at once.

## v6 — main database, Tracking, Add buttons
* Separate simulated **main insurance database** (`main_insurance.sqlite3`, accessed only through `members.py`).
* Clinic **Tracking** page, Add buttons for Document / Payment batches, Transmittal History filter and export, reports by day / week / month / year.

## v5 — QA baseline
* Full QA pass (103 tests, 20+ defects fixed). The report is kept in `docs/archive/QA_REPORT_v5.md`.
