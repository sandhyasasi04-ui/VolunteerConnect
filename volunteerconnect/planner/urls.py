from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("health/", views.health, name="health"),
    path("login/", auth_views.LoginView.as_view(template_name="planner/login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("api/state/", views.api_state, name="api_state"),
    path("shifts/", views.shifts_list, name="shifts"),
    path("shifts/new/", views.shift_create, name="shift_create"),
    path("shifts/<int:pk>/", views.shift_detail, name="shift_detail"),
    path("shifts/<int:pk>/edit/", views.shift_edit, name="shift_edit"),
    path("shifts/<int:pk>/cancel/", views.shift_cancel, name="shift_cancel"),
    path("shifts/<int:pk>/signup/", views.shift_signup, name="shift_signup"),
    path("shifts/<int:pk>/withdraw/", views.shift_withdraw, name="shift_withdraw"),
    path("shifts/<int:pk>/capacity/", views.shift_capacity, name="shift_capacity"),
    path("attendance/<int:signup_id>/", views.attendance_mark, name="attendance_mark"),
    path("events/new/", views.event_create, name="event_create"),
    path("announcements/new/", views.announcement_create, name="announcement_create"),
    path("roles/", views.roles_admin, name="roles"),
    path("roles/<int:pk>/<str:decision>/", views.roles_decide, name="roles_decide"),
    path("audit/", views.audit_log, name="audit"),
]
