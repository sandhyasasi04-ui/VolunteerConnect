"""Synthetic demo data only (no real personal data). Safe to run more than once."""
import os
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from planner import services
from planner.models import Announcement, Event, Shift, Volunteer, Zone

R = Volunteer.Role


class Command(BaseCommand):
    help = "Create demo zones, users, an event, shifts and a few sign-ups."

    def handle(self, *args, **options):
        pw = os.environ.get("DEMO_PASSWORD", "Demo@12345")

        zones = {n: Zone.objects.get_or_create(name=n, defaults={"description": d})[0] for n, d in [
            ("Registration", "Check-in desk and badges"),
            ("Food Court", "Water, snacks and meals"),
            ("Stage and AV", "Sound, lights and stage help"),
            ("Logistics", "Setup, signage and clean-up"),
        ]}

        def person(username, first, role, approved=True, zone=None, superuser=False):
            user, created = User.objects.get_or_create(username=username, defaults={"first_name": first})
            if created:
                user.set_password(pw)
            if superuser:
                user.is_superuser = user.is_staff = True
            user.save()
            vol, _ = Volunteer.objects.update_or_create(
                user=user, defaults={"role": role, "role_approved": approved, "zone": zone})
            return vol

        person("admin", "Asha", R.ADMIN, superuser=True)
        org = person("organizer1", "Karthik", R.ORGANIZER)
        person("lead_reg", "Meena", R.ZONE_LEAD, zone=zones["Registration"])
        person("pending_org", "Ravi", R.ORGANIZER, approved=False)
        vols = [person(f"vol{i}", name, R.VOLUNTEER) for i, name in enumerate(
            ["Divya", "Arun", "Lakshmi", "Suresh", "Nithya", "Vijay", "Priya", "Hari"], start=1)]

        event, _ = Event.objects.get_or_create(
            name="Community Clean-Up and Cultural Fest",
            defaults={"location": "Community Hall", "description": "Two-day neighbourhood fest.",
                      "created_by": org.user})

        if not Shift.objects.exists():
            day0 = timezone.localtime(timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)

            def mk(day, h1, h2, zone, title, cap):
                return Shift.objects.create(
                    event=event, zone=zones[zone], title=title, capacity=cap, created_by=org.user,
                    start=day0 + timedelta(days=day, hours=h1), end=day0 + timedelta(days=day, hours=h2))

            s1 = mk(0, 8, 12, "Registration", "Morning Check-in Desk", 3)
            s2 = mk(0, 10, 14, "Logistics", "Stage Setup Crew", 2)   # overlaps s1 on purpose
            s3 = mk(0, 12, 16, "Food Court", "Lunch Service", 4)
            s4 = mk(1, 9, 13, "Stage and AV", "Sound Desk Assistants", 2)
            s5 = mk(1, 13, 17, "Registration", "Afternoon Help Desk", 3)
            mk(1, 15, 19, "Logistics", "Clean-Up Team", 5)
            mk(2, 9, 12, "Food Court", "Breakfast Stall", 2)
            for v, s in [(vols[0], s1), (vols[1], s1), (vols[2], s2), (vols[3], s2),
                         (vols[4], s3), (vols[5], s4), (vols[6], s4), (vols[0], s5)]:
                services.signup_for_shift(v, s.pk)
            services.signup_for_shift(vols[7], s2.pk)  # s2 is full -> waitlisted
            Announcement.objects.create(title="Welcome volunteers!", body="Check your shifts and watch for live changes.",
                                        created_by=org.user)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"Logins (password: {pw}): admin, organizer1, lead_reg, pending_org, vol1 ... vol8")
