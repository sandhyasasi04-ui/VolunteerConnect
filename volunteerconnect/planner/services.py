"""Business rules for VolunteerConnect.

Why this file matters (FR-05, section 6 "Consistency"):
  * Every state change runs inside transaction.atomic().
  * The volunteer row is locked first, then the shift row (always in that order, so two
    requests can never deadlock). Locking the volunteer serialises that person's requests,
    which makes the overlap check race-free; locking the shift makes the capacity check
    race-free ("last seat" problem). On PostgreSQL this uses SELECT ... FOR UPDATE.
  * Database constraints (unique signup per shift/volunteer, end > start, capacity >= 1)
    are the final safety net if anything slips past the Python checks.
  * Rejected actions are written to the audit log AFTER the transaction is rolled back,
    so the history keeps them.
"""
import json

from django.db import transaction
from django.utils import timezone

from .models import Announcement, Attendance, AuditLog, Shift, Signup, Volunteer

ACCEPTED = AuditLog.Result.ACCEPTED
REJECTED = AuditLog.Result.REJECTED
IGNORED = AuditLog.Result.IGNORED
CONFIRMED = Signup.Status.CONFIRMED
WAITLISTED = Signup.Status.WAITLISTED
WITHDRAWN = Signup.Status.WITHDRAWN


class RuleError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def window(shift):
    s, e = timezone.localtime(shift.start), timezone.localtime(shift.end)
    return f"{s:%a %d %b}, {s:%H:%M}-{e:%H:%M}"


def log(actor, action, entity, entity_id=None, old=None, new=None, result=ACCEPTED, detail=""):
    return AuditLog.objects.create(
        actor=actor,
        actor_name=actor.username if actor else "system",
        action=action,
        entity=entity,
        entity_id=entity_id,
        old_state=json.dumps(old) if old is not None else "",
        new_state=json.dumps(new) if new is not None else "",
        result=result,
        detail=detail[:255],
    )


def notify(actor, title, body="", zone=None):
    """Schedule-change notification: shown on every dashboard and in the live ticker."""
    return Announcement.objects.create(title=title[:120], body=body[:400], zone=zone, created_by=actor)


def overlapping(volunteer, shift):
    """Confirmed signups of this volunteer that clash in time with `shift`."""
    return (
        Signup.objects.filter(
            volunteer=volunteer,
            status=CONFIRMED,
            shift__status=Shift.Status.OPEN,
            shift__start__lt=shift.end,
            shift__end__gt=shift.start,
        )
        .exclude(shift_id=shift.pk)
        .select_related("shift")
    )


def _lock_shift(shift_id):
    try:
        return Shift.objects.select_for_update().get(pk=shift_id)
    except Shift.DoesNotExist:
        raise RuleError("not_found", "That shift does not exist.")


# --------------------------------------------------------------------------- volunteers
def signup_for_shift(volunteer, shift_id):
    try:
        with transaction.atomic():
            vol = Volunteer.objects.select_for_update().select_related("user").get(pk=volunteer.pk)
            shift = _lock_shift(shift_id)
            if shift.status != Shift.Status.OPEN:
                raise RuleError("cancelled", "This shift has been cancelled.")
            if shift.end <= timezone.now():
                raise RuleError("past", "This shift has already ended.")

            existing = Signup.objects.filter(shift=shift, volunteer=vol).first()
            if existing and existing.status in (CONFIRMED, WAITLISTED):
                log(vol.user, "signup", "shift", shift.pk, {"status": existing.status}, {"status": existing.status},
                    IGNORED, f"Duplicate request ignored for '{shift.title}'")
                return {"ok": True, "code": "already", "message": f"You are already {existing.status} for '{shift.title}'."}

            clash = overlapping(vol, shift).first()
            if clash:
                raise RuleError("overlap", f"Overlaps with '{clash.shift.title}' ({window(clash.shift)}).")

            confirmed = shift.signups.filter(status=CONFIRMED).count()
            status = CONFIRMED if confirmed < shift.capacity else WAITLISTED
            old = {"status": existing.status} if existing else {"status": None}
            if existing:
                existing.status, existing.queued_at = status, timezone.now()
                existing.save(update_fields=["status", "queued_at", "updated_at"])
                signup = existing
            else:
                signup = Signup.objects.create(shift=shift, volunteer=vol, status=status)

            if status == CONFIRMED:
                msg = f"You're confirmed for '{shift.title}'."
                detail = f"{vol.display_name} confirmed for '{shift.title}'"
            else:
                pos = shift.signups.filter(status=WAITLISTED).count()
                msg = f"'{shift.title}' is full - you are #{pos} on the waitlist."
                detail = f"{vol.display_name} waitlisted (#{pos}) for '{shift.title}'"
            log(vol.user, "signup", "signup", signup.pk, old, {"status": status}, ACCEPTED, detail)
            return {"ok": True, "code": status, "message": msg}
    except RuleError as e:
        log(volunteer.user, "signup", "shift", shift_id, result=REJECTED, detail=e.message)
        return {"ok": False, "code": e.code, "message": e.message}


def withdraw_from_shift(volunteer, shift_id):
    try:
        with transaction.atomic():
            vol = Volunteer.objects.select_for_update().select_related("user").get(pk=volunteer.pk)
            shift = _lock_shift(shift_id)
            signup = Signup.objects.filter(shift=shift, volunteer=vol).first()
            if not signup or signup.status == WITHDRAWN:
                raise RuleError("not_registered", "You are not registered for this shift.")
            old = signup.status
            signup.status = WITHDRAWN
            signup.save(update_fields=["status", "updated_at"])
            log(vol.user, "withdraw", "signup", signup.pk, {"status": old}, {"status": WITHDRAWN}, ACCEPTED,
                f"{vol.display_name} withdrew from '{shift.title}'")
            title = shift.title
    except RuleError as e:
        log(volunteer.user, "withdraw", "shift", shift_id, result=REJECTED, detail=e.message)
        return {"ok": False, "code": e.code, "message": e.message}
    promote_waitlist(shift_id)  # outside the transaction above to keep lock order volunteer -> shift
    return {"ok": True, "code": "withdrawn", "message": f"You withdrew from '{title}'."}


def promote_waitlist(shift_id):
    """Fill free seats from the waitlist (oldest first), skipping anyone who now clashes."""
    promoted, skipped = [], set()
    while True:
        cand = (
            Signup.objects.filter(shift_id=shift_id, status=WAITLISTED)
            .exclude(pk__in=skipped)
            .order_by("queued_at", "id")
            .first()
        )
        if cand is None:
            return promoted
        with transaction.atomic():
            vol = Volunteer.objects.select_for_update().select_related("user").get(pk=cand.volunteer_id)
            shift = Shift.objects.select_for_update().get(pk=shift_id)
            if shift.status != Shift.Status.OPEN:
                return promoted
            if shift.signups.filter(status=CONFIRMED).count() >= shift.capacity:
                return promoted
            sig = Signup.objects.select_for_update().get(pk=cand.pk)
            if sig.status != WAITLISTED:
                continue
            if overlapping(vol, shift).exists():
                skipped.add(sig.pk)
                continue
            sig.status = CONFIRMED
            sig.save(update_fields=["status", "updated_at"])
            log(None, "promote", "signup", sig.pk, {"status": WAITLISTED}, {"status": CONFIRMED}, ACCEPTED,
                f"{vol.display_name} promoted from waitlist for '{shift.title}'")
            promoted.append(sig.pk)


# --------------------------------------------------------------------------- organizers
def publish_shift(actor, shift):
    with transaction.atomic():
        shift.created_by = actor
        shift.save()
        log(actor, "shift_create", "shift", shift.pk, None,
            {"title": shift.title, "capacity": shift.capacity}, ACCEPTED, f"Shift '{shift.title}' published ({window(shift)})")
        notify(actor, f"New shift: {shift.title}", f"{window(shift)} - {shift.capacity} seats", shift.zone)
    return shift


def _apply_capacity(shift, new_capacity, actor):
    """Caller must hold the shift lock. Extra confirmed volunteers (latest first) go to the waitlist."""
    old = shift.capacity
    shift.capacity = new_capacity
    shift.save(update_fields=["capacity", "updated_at"])
    confirmed = list(
        shift.signups.filter(status=CONFIRMED).select_related("volunteer__user").order_by("-queued_at", "-id")
    )
    moved = []
    for sig in confirmed[: max(len(confirmed) - new_capacity, 0)]:
        sig.status = WAITLISTED
        sig.save(update_fields=["status", "updated_at"])
        moved.append(sig)
        log(actor, "demote", "signup", sig.pk, {"status": CONFIRMED}, {"status": WAITLISTED}, ACCEPTED,
            f"{sig.volunteer.display_name} moved to waitlist after capacity cut on '{shift.title}'")
    log(actor, "capacity_change", "shift", shift.pk, {"capacity": old},
        {"capacity": new_capacity, "moved_to_waitlist": len(moved)}, ACCEPTED,
        f"Capacity of '{shift.title}' changed {old} to {new_capacity}")
    notify(actor, f"Capacity changed: {shift.title}", f"{old} to {new_capacity} seats; {len(moved)} moved to waitlist.", shift.zone)
    return old, moved


def change_capacity(actor, shift_id, new_capacity):
    try:
        new_capacity = int(new_capacity)
        if not 1 <= new_capacity <= 500:
            raise ValueError
    except (TypeError, ValueError):
        result = {"ok": False, "code": "invalid", "message": "Capacity must be a whole number from 1 to 500."}
        log(actor, "capacity_change", "shift", shift_id, result=REJECTED, detail=result["message"])
        return result
    try:
        with transaction.atomic():
            shift = _lock_shift(shift_id)
            if shift.capacity == new_capacity:
                return {"ok": True, "code": "unchanged", "message": "Capacity is already set to that value."}
            old, moved = _apply_capacity(shift, new_capacity, actor)
            title = shift.title
    except RuleError as e:
        log(actor, "capacity_change", "shift", shift_id, result=REJECTED, detail=e.message)
        return {"ok": False, "code": e.code, "message": e.message}
    promote_waitlist(shift_id)
    msg = f"Capacity of '{title}' changed from {old} to {new_capacity}."
    if moved:
        msg += f" {len(moved)} volunteer(s) moved to the waitlist - history kept in the audit trail."
    return {"ok": True, "code": "changed", "message": msg}


def update_shift(actor, shift_id, title, zone, capacity):
    with transaction.atomic():
        shift = _lock_shift(shift_id)
        old = {"title": shift.title, "zone": shift.zone.name}
        if shift.title != title or shift.zone_id != zone.pk:
            shift.title, shift.zone = title, zone
            shift.save(update_fields=["title", "zone", "updated_at"])
            log(actor, "shift_update", "shift", shift.pk, old, {"title": title, "zone": zone.name}, ACCEPTED,
                f"Shift '{title}' details updated")
        if shift.capacity != capacity:
            _apply_capacity(shift, capacity, actor)
    promote_waitlist(shift_id)


def cancel_shift(actor, shift_id):
    try:
        with transaction.atomic():
            shift = _lock_shift(shift_id)
            if shift.status == Shift.Status.CANCELLED:
                raise RuleError("already", "This shift is already cancelled.")
            shift.status = Shift.Status.CANCELLED
            shift.save(update_fields=["status", "updated_at"])
            log(actor, "shift_cancel", "shift", shift.pk, {"status": "open"}, {"status": "cancelled"}, ACCEPTED,
                f"Shift '{shift.title}' cancelled")
            notify(actor, f"Cancelled: {shift.title}", f"{window(shift)} will not run.", shift.zone)
            return {"ok": True, "code": "cancelled", "message": f"'{shift.title}' was cancelled."}
    except RuleError as e:
        log(actor, "shift_cancel", "shift", shift_id, result=REJECTED, detail=e.message)
        return {"ok": False, "code": e.code, "message": e.message}


def mark_attendance(actor, signup, status):
    if signup.status != CONFIRMED:
        msg = "Only confirmed volunteers can be marked."
        log(actor, "attendance", "signup", signup.pk, result=REJECTED, detail=msg)
        return {"ok": False, "code": "not_confirmed", "message": msg}
    att, _ = Attendance.objects.get_or_create(signup=signup, defaults={"status": status, "marked_by": actor})
    old = att.status
    att.status, att.marked_by = status, actor
    att.save()
    log(actor, "attendance", "signup", signup.pk, {"status": old}, {"status": status}, ACCEPTED,
        f"{signup.volunteer.display_name} marked {status} for '{signup.shift.title}'")
    return {"ok": True, "code": status, "message": f"{signup.volunteer.display_name} marked {status}."}
