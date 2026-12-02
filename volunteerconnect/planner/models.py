from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Zone(models.Model):
    name = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Event(models.Model):
    name = models.CharField(max_length=120)
    location = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Volunteer(models.Model):
    """Profile attached to a login. Holds the (approved) role used for authorization."""

    class Role(models.TextChoices):
        VOLUNTEER = "volunteer", "Volunteer"
        ORGANIZER = "organizer", "Organizer"
        ZONE_LEAD = "zone_lead", "Zone lead"
        ADMIN = "admin", "Administrator"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="volunteer")
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.VOLUNTEER)
    role_approved = models.BooleanField(default=True)
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL, related_name="leads")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__username"]

    @property
    def effective_role(self):
        """An unapproved role never grants permissions: it behaves as a plain volunteer."""
        if self.user.is_superuser:
            return self.Role.ADMIN
        return self.role if self.role_approved else self.Role.VOLUNTEER

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username

    def __str__(self):
        return f"{self.display_name} ({self.role})"


class Shift(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CANCELLED = "cancelled", "Cancelled"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="shifts")
    zone = models.ForeignKey(Zone, on_delete=models.PROTECT, related_name="shifts")
    title = models.CharField(max_length=120)
    start = models.DateTimeField()
    end = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(500)])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="shifts_created")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(end__gt=F("start")), name="shift_end_after_start"),
            models.CheckConstraint(condition=Q(capacity__gte=1), name="shift_capacity_at_least_one"),
        ]

    def clean(self):
        if self.start and self.end and self.end <= self.start:
            raise ValidationError("The shift must end after it starts.")

    def __str__(self):
        return self.title


class Signup(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        WAITLISTED = "waitlisted", "Waitlisted"
        WITHDRAWN = "withdrawn", "Withdrawn"

    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="signups")
    volunteer = models.ForeignKey(Volunteer, on_delete=models.CASCADE, related_name="signups")
    status = models.CharField(max_length=10, choices=Status.choices)
    queued_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["queued_at", "id"]
        constraints = [
            # Idempotency: one row per volunteer per shift, so a double click can never double-book.
            models.UniqueConstraint(fields=["shift", "volunteer"], name="uniq_signup_per_shift_volunteer"),
        ]

    def __str__(self):
        return f"{self.volunteer} -> {self.shift} [{self.status}]"


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"

    signup = models.OneToOneField(Signup, on_delete=models.CASCADE, related_name="attendance")
    status = models.CharField(max_length=8, choices=Status.choices)
    marked_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="attendance_marked")
    marked_at = models.DateTimeField(auto_now=True)


class Announcement(models.Model):
    title = models.CharField(max_length=120)
    body = models.CharField(max_length=400, blank=True)
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL, related_name="announcements")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="announcements")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.title


class AuditLog(models.Model):
    """FR-07: who did what, when, old/new state and the result (also for rejected actions)."""

    class Result(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        IGNORED = "ignored", "Ignored (duplicate)"

    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries")
    actor_name = models.CharField(max_length=150)
    action = models.CharField(max_length=40)
    entity = models.CharField(max_length=40)
    entity_id = models.PositiveIntegerField(null=True, blank=True)
    old_state = models.TextField(blank=True)
    new_state = models.TextField(blank=True)
    result = models.CharField(max_length=10, choices=Result.choices)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M:%S} {self.actor_name} {self.action} {self.result}"
