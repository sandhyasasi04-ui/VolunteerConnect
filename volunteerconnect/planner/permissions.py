from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse

from .models import Volunteer

R = Volunteer.Role
MANAGERS = (R.ORGANIZER, R.ADMIN)
STAFF = (R.ORGANIZER, R.ZONE_LEAD, R.ADMIN)


def get_volunteer(user):
    cached = getattr(user, "_vc_volunteer", None)
    if cached is None:
        cached, _ = Volunteer.objects.select_related("user", "zone").get_or_create(
            user=user, defaults={"role": R.ADMIN if user.is_superuser else R.VOLUNTEER}
        )
        user._vc_volunteer = cached
    return cached


def role_of(user):
    return get_volunteer(user).effective_role


def can_manage_shifts(user):
    return role_of(user) in MANAGERS


def can_post_announcement(user):
    return role_of(user) in STAFF


def can_mark_attendance(user, shift):
    vol = get_volunteer(user)
    role = vol.effective_role
    if role in MANAGERS:
        return True
    return role == R.ZONE_LEAD and vol.zone_id == shift.zone_id


def wants_json(request):
    return request.headers.get("X-Requested-With") == "fetch" or "application/json" in request.headers.get("Accept", "")


def role_required(*roles):
    """Server-side authorization. Never rely on hidden buttons in the UI."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if role_of(request.user) not in roles:
                if wants_json(request):
                    return JsonResponse(
                        {"ok": False, "code": "forbidden", "message": "Your role is not allowed to do this."},
                        status=403,
                    )
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return login_required(wrapper)

    return decorator
