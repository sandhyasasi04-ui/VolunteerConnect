from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import services
from .forms import AnnouncementForm, EventForm, RegisterForm, ShiftCreateForm, ShiftEditForm
from .models import Announcement, Attendance, AuditLog, Event, Shift, Signup, Volunteer, Zone
from .permissions import (MANAGERS, R, STAFF, can_mark_attendance, can_post_announcement, get_volunteer,
                          role_of, role_required, wants_json)

CONFIRMED, WAITLISTED = Signup.Status.CONFIRMED, Signup.Status.WAITLISTED


def health(request):
    return HttpResponse("ok")


def _annotated_shifts():
    return Shift.objects.select_related("event", "zone").annotate(
        confirmed=Count("signups", filter=Q(signups__status=CONFIRMED)),
        waitlisted=Count("signups", filter=Q(signups__status=WAITLISTED)),
    )


def _respond(request, result, fallback="dashboard"):
    """JSON for the live dashboard (fetch), flash message + redirect for normal forms."""
    if wants_json(request):
        return JsonResponse(result, status=200 if result["ok"] else 409)
    (messages.success if result["ok"] else messages.error)(request, result["message"])
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(fallback)


# --------------------------------------------------------------------------- auth
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        if form.cleaned_data["role"] != Volunteer.Role.VOLUNTEER:
            messages.info(request, "Your role request is waiting for admin approval. You can volunteer in the meantime.")
        else:
            messages.success(request, "Welcome to VolunteerConnect!")
        return redirect("dashboard")
    return render(request, "planner/register.html", {"form": form})


# --------------------------------------------------------------------------- dashboard + live API
@login_required
def dashboard(request):
    ctx = {"announce_form": AnnouncementForm()}
    return render(request, "planner/dashboard.html", ctx)


@login_required
@require_GET
def api_state(request):
    """Polled by the dashboard every few seconds (FR-04). Returns the whole live picture."""
    vol = get_volunteer(request.user)
    now = timezone.now()
    shifts = list(
        _annotated_shifts().filter(status=Shift.Status.OPEN, end__gt=now).order_by("start", "id")[:40]
    )
    mine = {s.shift_id: s.status for s in Signup.objects.filter(volunteer=vol).exclude(status=Signup.Status.WITHDRAWN)}
    my_confirmed = list(
        Signup.objects.filter(volunteer=vol, status=CONFIRMED, shift__status=Shift.Status.OPEN).select_related("shift")
    )

    def clash_for(sh):
        for s in my_confirmed:
            if s.shift_id != sh.id and s.shift.start < sh.end and s.shift.end > sh.start:
                return s.shift.title
        return ""

    shift_rows, zones = [], {}
    for sh in shifts:
        local = timezone.localtime(sh.start)
        z = zones.setdefault(sh.zone.name, {"name": sh.zone.name, "capacity": 0, "confirmed": 0})
        z["capacity"] += sh.capacity
        z["confirmed"] += min(sh.confirmed, sh.capacity)
        shift_rows.append({
            "id": sh.id,
            "title": sh.title,
            "event": sh.event.name,
            "zone": sh.zone.name,
            "when": services.window(sh),
            "day": f"{local:%d %b}",
            "capacity": sh.capacity,
            "confirmed": sh.confirmed,
            "waitlisted": sh.waitlisted,
            "vacancies": max(sh.capacity - sh.confirmed, 0),
            "my_status": mine.get(sh.id, ""),
            "conflict": "" if sh.id in mine else clash_for(sh),
        })

    feed = [{
        "id": a.id,
        "time": f"{timezone.localtime(a.created_at):%H:%M:%S}",
        "actor": a.actor_name,
        "result": a.result,
        "text": a.detail or a.action,
    } for a in AuditLog.objects.all()[:12]]

    news = [{
        "id": n.id,
        "title": n.title,
        "body": n.body,
        "zone": n.zone.name if n.zone else "",
        "time": f"{timezone.localtime(n.created_at):%d %b %H:%M}",
    } for n in Announcement.objects.select_related("zone")[:5]]

    role = role_of(request.user)
    stats = {
        "open_shifts": len(shift_rows),
        "vacancies": sum(r["vacancies"] for r in shift_rows),
        "confirmed": sum(min(r["confirmed"], r["capacity"]) for r in shift_rows),
        "waitlisted": sum(r["waitlisted"] for r in shift_rows),
        "mine": len(my_confirmed),
        "volunteers": Volunteer.objects.filter(role_approved=True).count(),
    }
    return JsonResponse({
        "server_time": f"{timezone.localtime(now):%H:%M:%S}",
        "role": role,
        "stats": stats,
        "shifts": shift_rows,
        "zones": list(zones.values()),
        "feed": feed,
        "announcements": news,
        "pending_roles": Volunteer.objects.filter(role_approved=False).count() if role == R.ADMIN else 0,
    })


# --------------------------------------------------------------------------- shifts
@login_required
def shifts_list(request):
    vol = get_volunteer(request.user)
    qs = _annotated_shifts().filter(status=Shift.Status.OPEN, end__gt=timezone.now())
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(event__name__icontains=q) | Q(zone__name__icontains=q))
    zone = request.GET.get("zone", "")
    if zone.isdigit():
        qs = qs.filter(zone_id=int(zone))
    availability = request.GET.get("availability", "all")
    if availability == "open":
        qs = qs.filter(confirmed__lt=F("capacity"))
    elif availability == "full":
        qs = qs.filter(confirmed__gte=F("capacity"))
    elif availability == "mine":
        mine_ids = Signup.objects.filter(volunteer=vol, status__in=[CONFIRMED, WAITLISTED]).values("shift_id")
        qs = qs.filter(pk__in=mine_ids)
    shifts = list(qs.order_by("start", "id")[:100])
    mine = {s.shift_id: s.status for s in Signup.objects.filter(volunteer=vol).exclude(status=Signup.Status.WITHDRAWN)}
    for s in shifts:
        s.my_status = mine.get(s.id, "")
        s.vacancies = max(s.capacity - s.confirmed, 0)
    return render(request, "planner/shifts.html", {
        "shifts": shifts, "zones": Zone.objects.all(), "q": q, "zone": zone, "availability": availability,
    })


@login_required
def shift_detail(request, pk):
    shift = get_object_or_404(_annotated_shifts(), pk=pk)
    vol = get_volunteer(request.user)
    roster = []
    can_roster = role_of(request.user) in STAFF
    if can_roster:
        roster = (shift.signups.exclude(status=Signup.Status.WITHDRAWN)
                  .select_related("volunteer__user", "attendance").order_by("status", "queued_at"))
    my = Signup.objects.filter(shift=shift, volunteer=vol).exclude(status=Signup.Status.WITHDRAWN).first()
    return render(request, "planner/shift_detail.html", {
        "shift": shift, "roster": roster, "can_roster": can_roster, "my_signup": my,
        "vacancies": max(shift.capacity - shift.confirmed, 0),
        "can_mark": can_mark_attendance(request.user, shift),
        "window": services.window(shift),
    })


@role_required(*MANAGERS)
def shift_create(request):
    form = ShiftCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        shift = services.publish_shift(request.user, form.save(commit=False))
        messages.success(request, f"Shift '{shift.title}' published.")
        return redirect("shift_detail", pk=shift.pk)
    return render(request, "planner/form.html", {
        "form": form, "heading": "Publish a shift", "submit": "Publish shift",
        "hint": "" if Event.objects.exists() else "Create an event first, then publish shifts for it.",
    })


@role_required(*MANAGERS)
def event_create(request):
    form = EventForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ev = form.save(commit=False)
        ev.created_by = request.user
        ev.save()
        services.log(request.user, "event_create", "event", ev.pk, None, {"name": ev.name}, services.ACCEPTED,
                     f"Event '{ev.name}' created")
        messages.success(request, f"Event '{ev.name}' created. Now publish its shifts.")
        return redirect("shift_create")
    return render(request, "planner/form.html", {"form": form, "heading": "Create an event", "submit": "Create event"})


@role_required(*MANAGERS)
def shift_edit(request, pk):
    shift = get_object_or_404(Shift, pk=pk)
    initial = {"title": shift.title, "zone": shift.zone_id, "capacity": shift.capacity}
    form = ShiftEditForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        services.update_shift(request.user, shift.pk, d["title"], d["zone"], d["capacity"])
        messages.success(request, "Shift updated. Audit history was kept.")
        return redirect("shift_detail", pk=shift.pk)
    return render(request, "planner/form.html", {
        "form": form, "heading": f"Edit: {shift.title}", "submit": "Save changes",
        "hint": "Lowering capacity moves the most recent sign-ups to the waitlist. Nothing is deleted.",
    })


@role_required(*MANAGERS)
@require_POST
def shift_cancel(request, pk):
    return _respond(request, services.cancel_shift(request.user, pk), "shifts")


@login_required
@require_POST
def shift_signup(request, pk):
    return _respond(request, services.signup_for_shift(get_volunteer(request.user), pk))


@login_required
@require_POST
def shift_withdraw(request, pk):
    return _respond(request, services.withdraw_from_shift(get_volunteer(request.user), pk))


@role_required(*MANAGERS)
@require_POST
def shift_capacity(request, pk):
    return _respond(request, services.change_capacity(request.user, pk, request.POST.get("capacity")))


# --------------------------------------------------------------------------- attendance, announcements
@login_required
@require_POST
def attendance_mark(request, signup_id):
    signup = get_object_or_404(Signup.objects.select_related("shift", "volunteer__user"), pk=signup_id)
    if not can_mark_attendance(request.user, signup.shift):
        raise PermissionDenied
    status = request.POST.get("status")
    if status not in Attendance.Status.values:
        messages.error(request, "Choose present or absent.")
        return redirect("shift_detail", pk=signup.shift_id)
    result = services.mark_attendance(request.user, signup, status)
    (messages.success if result["ok"] else messages.error)(request, result["message"])
    return redirect("shift_detail", pk=signup.shift_id)


@login_required
@require_POST
def announcement_create(request):
    if not can_post_announcement(request.user):
        raise PermissionDenied
    form = AnnouncementForm(request.POST)
    if form.is_valid():
        a = form.save(commit=False)
        a.created_by = request.user
        a.save()
        services.log(request.user, "announcement", "announcement", a.pk, None, {"title": a.title}, services.ACCEPTED,
                     f"Announcement: {a.title}")
        messages.success(request, "Announcement sent to every dashboard.")
    else:
        messages.error(request, "Announcement needs a title (max 120 characters).")
    return redirect("dashboard")


# --------------------------------------------------------------------------- admin: role approval
@role_required(R.ADMIN)
def roles_admin(request):
    pending = Volunteer.objects.filter(role_approved=False).select_related("user", "zone")
    people = Volunteer.objects.filter(role_approved=True).select_related("user", "zone").order_by("role", "user__username")
    return render(request, "planner/roles.html", {"pending": pending, "people": people})


@role_required(R.ADMIN)
@require_POST
def roles_decide(request, pk, decision):
    vol = get_object_or_404(Volunteer.objects.select_related("user"), pk=pk)
    if decision not in ("approve", "reject"):
        raise PermissionDenied
    old = {"role": vol.role, "approved": vol.role_approved}
    if decision == "approve":
        vol.role_approved = True
        msg = f"{vol.display_name} approved as {vol.get_role_display()}."
    else:
        vol.role, vol.role_approved = Volunteer.Role.VOLUNTEER, True
        msg = f"{vol.display_name}'s request was declined; they stay a volunteer."
    vol.save()
    services.log(request.user, f"role_{decision}", "volunteer", vol.pk, old,
                 {"role": vol.role, "approved": vol.role_approved}, services.ACCEPTED, msg)
    messages.success(request, msg)
    return redirect("roles")


# --------------------------------------------------------------------------- audit trail
@login_required
def audit_log(request):
    qs = AuditLog.objects.all()
    if role_of(request.user) not in STAFF:
        qs = qs.filter(actor=request.user)
    result = request.GET.get("result", "")
    if result in AuditLog.Result.values:
        qs = qs.filter(result=result)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(detail__icontains=q) | Q(actor_name__icontains=q) | Q(action__icontains=q))
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "planner/audit.html", {"page": page, "result": result, "q": q})
