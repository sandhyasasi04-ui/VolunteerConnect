# MINI PROJECT REPORT

**Project title:** VolunteerConnect - Live Shift Planner
**Framework:** Django (Cybernaut SRS 10, Real-Time Web Application)

**Submitted by:** Sandhya. S
**Department:** Electronics and Communication Engineering (ECE)
**Student / Team ID:** ________   **Batch:** ________
**Mentor:** ________   **Mentor signature:** ________
**SRS version:** 2.0   **Review dates:** CP-1 ____ CP-2 ____ CP-3 ____ CP-4 ____ CP-5 ____ CP-6 ____

---

## 01. Project registration
Assigned title, framework decision (Django: built-in auth, ORM transactions/row locks, CSRF, migrations), database (SQLite local, PostgreSQL on Render), data rights (all data is synthetic).

## 02. Problem description
Community organisations schedule volunteers across events but face overlapping assignments and outdated headcounts.
* **Personas:** Volunteer, Organizer, Zone lead, Administrator (describe what each does).
* **Measurable objectives:** (1) zero overlapping confirmed shifts per volunteer; (2) confirmed never exceeds capacity; (3) every action audited; (4) dashboard fresh within 3 s.
* **Assumptions:** one organisation, synthetic data, polling is acceptable for "live".
* **Exclusions:** payment gateways, external private accounts, restricted personal data.

## 03. SRS
FR-01 to FR-08 and the non-functional requirements (copy from the PDF, add "how I met it").
Insert the **role-permission matrix** (README section 7) and the **three acceptance criteria**.

## 04. System design
* Architecture diagram: Browser (dashboard polling) -> Django views -> services (transactions) -> PostgreSQL/SQLite.
* ER model: Zone, Event, Shift, Volunteer, Signup, Attendance, Announcement, AuditLog (draw with draw.io; note unique and check constraints).
* Page / API map: `/`, `/shifts/`, `/shifts/<id>/`, `/api/state/`, `/shifts/<id>/signup|withdraw|capacity/`, `/roles/`, `/audit/`.
* State transitions: Signup: none -> confirmed / waitlisted -> withdrawn; waitlisted -> confirmed (promotion); confirmed -> waitlisted (capacity cut).

## 05. Implementation
Dependencies (`requirements.txt`), migrations, validations (forms + DB constraints), real-time method (3 s polling and why), setup and deployment on Render.

## 06. Evidence
* Two-browser demonstration screenshots with **three timestamped events** (use the dashboard live-activity list and Audit trail).
* Concurrency / rollback evidence: test 02, 08 and 29 output; rejected actions in the audit trail.
* Logs.

## 07. Testing results
Table of test cases (test name, input, expected, actual, pass/fail), failures found and bug fixes, final `python manage.py test -v 2` output, and how you solved the mentor's unseen challenge at CP-5.

## 08. Screenshots, risks and conclusion
Screenshots (login, dashboard, shifts, roster, roles, audit), Git history (`git log --oneline`), risks (polling load, free-tier sleep), security/privacy controls, conclusion, and the originality declaration (including disclosure of AI assistance).
