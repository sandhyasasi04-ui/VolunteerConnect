"""Automated tests (FR-08, section 9 quality gate: 15+ live/fixture tests).

Run with:  python manage.py test -v 2
"""
import threading
from datetime import timedelta
from unittest import skipUnless

from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Attendance, AuditLog, Event, Shift, Signup, Volunteer, Zone

R = Volunteer.Role
FMT = "%Y-%m-%dT%H:%M"


def make_user(name, role=R.VOLUNTEER, approved=True, zone=None, superuser=False):
    user = User.objects.create_user(name, password="Pass@12345", first_name=name.title(), is_superuser=superuser)
    vol = Volunteer.objects.create(user=user, role=role, role_approved=approved, zone=zone)
    return user, vol


class Base(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name="Registration")
        self.zone2 = Zone.objects.create(name="Logistics")
        self.event = Event.objects.create(name="Fest")
        self.base = timezone.now().replace(minute=0, second=0, microsecond=0) + timedelta(days=2)

    def shift(self, title="S", start_h=0, hours=4, cap=2, zone=None):
        start = self.base + timedelta(hours=start_h)
        return Shift.objects.create(event=self.event, zone=zone or self.zone, title=title,
                                    start=start, end=start + timedelta(hours=hours), capacity=cap)

    def login(self, user):
        c = Client()
        self.assertTrue(c.login(username=user.username, password="Pass@12345"))
        return c


class BookingRuleTests(Base):
    def test_01_signup_confirms_when_seat_free(self):
        _, v = make_user("a")
        r = services.signup_for_shift(v, self.shift().id)
        self.assertTrue(r["ok"])
        self.assertEqual(r["code"], "confirmed")

    def test_02_last_seat_second_volunteer_is_waitlisted(self):
        _, a = make_user("a"); _, b = make_user("b")
        s = self.shift(cap=1)
        self.assertEqual(services.signup_for_shift(a, s.id)["code"], "confirmed")
        self.assertEqual(services.signup_for_shift(b, s.id)["code"], "waitlisted")
        self.assertEqual(s.signups.filter(status="confirmed").count(), 1)

    def test_03_duplicate_signup_is_idempotent(self):
        _, a = make_user("a")
        s = self.shift()
        services.signup_for_shift(a, s.id)
        r = services.signup_for_shift(a, s.id)
        self.assertEqual(r["code"], "already")
        self.assertEqual(Signup.objects.filter(shift=s, volunteer=a).count(), 1)

    def test_04_overlapping_shift_rejected(self):
        _, a = make_user("a")
        s1, s2 = self.shift("one", 0, 4), self.shift("two", 2, 4)
        services.signup_for_shift(a, s1.id)
        r = services.signup_for_shift(a, s2.id)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "overlap")
        self.assertFalse(Signup.objects.filter(shift=s2, volunteer=a).exists())

    def test_05_back_to_back_shifts_are_allowed(self):
        _, a = make_user("a")
        s1, s2 = self.shift("one", 0, 4), self.shift("two", 4, 4)
        services.signup_for_shift(a, s1.id)
        self.assertTrue(services.signup_for_shift(a, s2.id)["ok"])

    def test_06_withdraw_promotes_first_waitlisted(self):
        _, a = make_user("a"); _, b = make_user("b")
        s = self.shift(cap=1)
        services.signup_for_shift(a, s.id); services.signup_for_shift(b, s.id)
        services.withdraw_from_shift(a, s.id)
        self.assertEqual(Signup.objects.get(shift=s, volunteer=b).status, "confirmed")
        self.assertEqual(Signup.objects.get(shift=s, volunteer=a).status, "withdrawn")

    def test_07_promotion_skips_volunteer_who_now_clashes(self):
        _, a = make_user("a"); _, b = make_user("b")
        s, clash = self.shift("full", 0, 4, cap=1), self.shift("clash", 2, 4, cap=3)
        services.signup_for_shift(a, s.id)
        services.signup_for_shift(b, s.id)            # waitlisted
        services.signup_for_shift(b, clash.id)         # confirmed elsewhere, clashes with `s`
        services.withdraw_from_shift(a, s.id)
        self.assertEqual(Signup.objects.get(shift=s, volunteer=b).status, "waitlisted")

    def test_08_capacity_cut_moves_latest_to_waitlist_and_keeps_history(self):
        org, _ = make_user("org", R.ORGANIZER)
        vols = [make_user(n)[1] for n in ("a", "b", "c")]
        s = self.shift(cap=3)
        for v in vols:
            services.signup_for_shift(v, s.id)
        before = AuditLog.objects.count()
        r = services.change_capacity(org, s.id, 1)
        self.assertTrue(r["ok"])
        status = {sg.volunteer.user.username: sg.status for sg in s.signups.select_related("volunteer__user")}
        self.assertEqual(status, {"a": "confirmed", "b": "waitlisted", "c": "waitlisted"})
        self.assertGreater(AuditLog.objects.count(), before)           # history grew, nothing lost
        self.assertTrue(AuditLog.objects.filter(action="capacity_change").exists())

    def test_09_capacity_increase_promotes_waitlist(self):
        org, _ = make_user("org", R.ORGANIZER)
        _, a = make_user("a"); _, b = make_user("b")
        s = self.shift(cap=1)
        services.signup_for_shift(a, s.id); services.signup_for_shift(b, s.id)
        services.change_capacity(org, s.id, 2)
        self.assertEqual(Signup.objects.get(shift=s, volunteer=b).status, "confirmed")

    def test_10_invalid_capacity_rejected(self):
        org, _ = make_user("org", R.ORGANIZER)
        s = self.shift(cap=2)
        self.assertFalse(services.change_capacity(org, s.id, 0)["ok"])
        self.assertFalse(services.change_capacity(org, s.id, "abc")["ok"])
        s.refresh_from_db()
        self.assertEqual(s.capacity, 2)

    def test_11_cancelled_shift_cannot_be_joined(self):
        org, _ = make_user("org", R.ORGANIZER)
        _, a = make_user("a")
        s = self.shift()
        services.cancel_shift(org, s.id)
        r = services.signup_for_shift(a, s.id)
        self.assertEqual(r["code"], "cancelled")

    def test_12_withdraw_when_not_registered_is_rejected(self):
        _, a = make_user("a")
        self.assertFalse(services.withdraw_from_shift(a, self.shift().id)["ok"])

    def test_13_rejected_actions_are_audited(self):
        _, a = make_user("a")
        s1, s2 = self.shift("one", 0, 4), self.shift("two", 1, 4)
        services.signup_for_shift(a, s1.id); services.signup_for_shift(a, s2.id)
        entry = AuditLog.objects.filter(result="rejected", action="signup").first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.actor_name, "a")

    def test_14_database_blocks_duplicate_signup_rows(self):
        _, a = make_user("a")
        s = self.shift()
        Signup.objects.create(shift=s, volunteer=a, status="confirmed")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Signup.objects.create(shift=s, volunteer=a, status="confirmed")

    def test_15_database_blocks_shift_ending_before_start(self):
        start = self.base
        with self.assertRaises(IntegrityError), transaction.atomic():
            Shift.objects.create(event=self.event, zone=self.zone, title="bad", start=start,
                                 end=start - timedelta(hours=1), capacity=2)


class PermissionTests(Base):
    def payload(self):
        return {"event": self.event.id, "zone": self.zone.id, "title": "New", "capacity": 3,
                "start": (self.base).strftime(FMT), "end": (self.base + timedelta(hours=3)).strftime(FMT)}

    def test_16_volunteer_cannot_publish_shift(self):
        u, _ = make_user("a")
        r = self.login(u).post(reverse("shift_create"), self.payload())
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Shift.objects.count(), 0)

    def test_17_unapproved_organizer_has_no_organizer_rights(self):
        u, _ = make_user("pend", R.ORGANIZER, approved=False)
        r = self.login(u).post(reverse("shift_create"), self.payload())
        self.assertEqual(r.status_code, 403)

    def test_18_approved_organizer_can_publish_shift(self):
        u, _ = make_user("org", R.ORGANIZER)
        r = self.login(u).post(reverse("shift_create"), self.payload())
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Shift.objects.filter(title="New").exists())

    def test_19_volunteer_cannot_change_capacity_via_direct_post(self):
        u, _ = make_user("a")
        s = self.shift(cap=2)
        r = self.login(u).post(reverse("shift_capacity", args=[s.id]), {"capacity": 9},
                               HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 403)
        s.refresh_from_db()
        self.assertEqual(s.capacity, 2)

    def test_20_zone_lead_marks_only_own_zone(self):
        u, _ = make_user("lead", R.ZONE_LEAD, zone=self.zone)
        _, vol = make_user("v")
        mine, other = self.shift("mine", 0, zone=self.zone), self.shift("other", 6, zone=self.zone2)
        s_mine = Signup.objects.create(shift=mine, volunteer=vol, status="confirmed")
        s_other = Signup.objects.create(shift=other, volunteer=vol, status="confirmed")
        c = self.login(u)
        self.assertEqual(c.post(reverse("attendance_mark", args=[s_other.id]), {"status": "present"}).status_code, 403)
        self.assertEqual(c.post(reverse("attendance_mark", args=[s_mine.id]), {"status": "present"}).status_code, 302)
        self.assertEqual(Attendance.objects.get(signup=s_mine).status, "present")

    def test_21_admin_approval_grants_organizer_rights(self):
        admin, _ = make_user("boss", R.ADMIN, superuser=True)
        pend_user, pend = make_user("pend", R.ORGANIZER, approved=False)
        self.login(admin).post(reverse("roles_decide", args=[pend.id, "approve"]))
        pend.refresh_from_db()
        self.assertTrue(pend.role_approved)
        self.assertEqual(self.login(pend_user).get(reverse("shift_create")).status_code, 200)

    def test_22_csrf_is_enforced_on_state_changes(self):
        u, _ = make_user("a")
        s = self.shift()
        c = Client(enforce_csrf_checks=True)
        c.login(username="a", password="Pass@12345")
        self.assertEqual(c.post(reverse("shift_signup", args=[s.id])).status_code, 403)
        self.assertFalse(Signup.objects.exists())

    def test_23_anonymous_users_are_redirected_to_login(self):
        s = self.shift()
        for url in (reverse("api_state"), reverse("dashboard"), reverse("shifts")):
            r = Client().get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login/", r["Location"])
        self.assertEqual(Client().post(reverse("shift_signup", args=[s.id])).status_code, 302)


class LiveApiAndFilterTests(Base):
    def test_24_api_state_reports_live_picture(self):
        u, v = make_user("a")
        s = self.shift(cap=2)
        services.signup_for_shift(v, s.id)
        data = self.login(u).get(reverse("api_state")).json()
        self.assertIn("server_time", data)
        row = data["shifts"][0]
        self.assertEqual((row["confirmed"], row["vacancies"], row["my_status"]), (1, 1, "confirmed"))
        self.assertEqual(data["stats"]["mine"], 1)
        self.assertTrue(data["feed"])

    def test_25_api_state_flags_clashing_shift(self):
        u, v = make_user("a")
        s1, s2 = self.shift("one", 0, 4), self.shift("two", 2, 4)
        services.signup_for_shift(v, s1.id)
        rows = {r["id"]: r for r in self.login(u).get(reverse("api_state")).json()["shifts"]}
        self.assertEqual(rows[s2.id]["conflict"], "one")

    def test_26_two_clients_see_latest_state(self):
        ua, va = make_user("a"); ub, _ = make_user("b")
        s = self.shift(cap=1)
        cb = self.login(ub)
        self.assertEqual(cb.get(reverse("api_state")).json()["shifts"][0]["vacancies"], 1)
        services.signup_for_shift(va, s.id)
        self.assertEqual(cb.get(reverse("api_state")).json()["shifts"][0]["vacancies"], 0)

    def test_27_search_filter_and_empty_state(self):
        u, _ = make_user("a")
        self.shift("Sound Desk")
        c = self.login(u)
        self.assertContains(c.get(reverse("shifts"), {"q": "sound"}), "Sound Desk")
        self.assertContains(c.get(reverse("shifts"), {"q": "zzz-none"}), "No shifts match these filters")

    def test_28_json_signup_endpoint_reports_rejections(self):
        u, v = make_user("a")
        s1, s2 = self.shift("one", 0, 4), self.shift("two", 1, 4)
        c = self.login(u)
        self.assertEqual(c.post(reverse("shift_signup", args=[s1.id]), HTTP_X_REQUESTED_WITH="fetch").status_code, 200)
        r = c.post(reverse("shift_signup", args=[s2.id]), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "overlap")


@skipUnless(connection.vendor == "postgresql", "needs PostgreSQL row locks (run against Render/Postgres)")
class ConcurrencyTests(TransactionTestCase):
    def test_29_simultaneous_last_seat_only_one_wins(self):
        zone = Zone.objects.create(name="Z")
        ev = Event.objects.create(name="E")
        start = timezone.now() + timedelta(days=2)
        shift = Shift.objects.create(event=ev, zone=zone, title="Race", start=start, end=start + timedelta(hours=3), capacity=1)
        vols = [make_user(f"v{i}")[1] for i in range(6)]
        results = []

        def worker(vol):
            try:
                results.append(services.signup_for_shift(vol, shift.id)["code"])
            finally:
                connection.close()

        threads = [threading.Thread(target=worker, args=(v,)) for v in vols]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(results.count("confirmed"), 1)
        self.assertEqual(Signup.objects.filter(shift=shift, status="confirmed").count(), 1)
