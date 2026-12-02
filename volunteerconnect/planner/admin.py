from django.contrib import admin

from .models import Announcement, Attendance, AuditLog, Event, Shift, Signup, Volunteer, Zone

admin.site.register(Zone)
admin.site.register(Event)
admin.site.register(Announcement)
admin.site.register(Attendance)


@admin.register(Volunteer)
class VolunteerAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "role_approved", "zone")
    list_filter = ("role", "role_approved")


@admin.register(Shift)
class ShiftAdmin(admin.ModelAdmin):
    list_display = ("title", "zone", "start", "end", "capacity", "status")
    list_filter = ("zone", "status")


@admin.register(Signup)
class SignupAdmin(admin.ModelAdmin):
    list_display = ("shift", "volunteer", "status", "queued_at")
    list_filter = ("status",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor_name", "action", "entity", "result", "detail")
    list_filter = ("result", "action")

    # The audit trail is append-only.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
