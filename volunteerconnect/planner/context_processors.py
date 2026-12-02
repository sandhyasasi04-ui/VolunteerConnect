from .models import Volunteer
from .permissions import MANAGERS, STAFF, get_volunteer


def nav(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    vol = get_volunteer(user)
    role = vol.effective_role
    return {
        "me": vol,
        "my_role": role,
        "my_role_label": dict(Volunteer.Role.choices).get(role, role),
        "can_manage": role in MANAGERS,
        "can_announce": role in STAFF,
        "is_admin": role == Volunteer.Role.ADMIN,
    }
