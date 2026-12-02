from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Announcement, Event, Shift, Volunteer, Zone

DT_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(max_length=40, label="First name")
    role = forms.ChoiceField(
        choices=[
            (Volunteer.Role.VOLUNTEER, "Volunteer"),
            (Volunteer.Role.ORGANIZER, "Organizer (needs admin approval)"),
            (Volunteer.Role.ZONE_LEAD, "Zone lead (needs admin approval)"),
        ],
        initial=Volunteer.Role.VOLUNTEER,
    )
    zone = forms.ModelChoiceField(Zone.objects.all(), required=False, label="Zone (zone leads only)")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name")

    def clean(self):
        data = super().clean()
        if data.get("role") == Volunteer.Role.ZONE_LEAD and not data.get("zone"):
            self.add_error("zone", "Choose the zone you want to lead.")
        return data

    def save(self, commit=True):
        user = super().save(commit=commit)
        role = self.cleaned_data["role"]
        Volunteer.objects.create(
            user=user,
            role=role,
            role_approved=(role == Volunteer.Role.VOLUNTEER),  # elevated roles wait for an admin
            zone=self.cleaned_data.get("zone") if role == Volunteer.Role.ZONE_LEAD else None,
        )
        return user


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["name", "location", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class ShiftCreateForm(forms.ModelForm):
    class Meta:
        model = Shift
        fields = ["event", "zone", "title", "start", "end", "capacity"]
        widgets = {
            "start": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "end": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["start"].input_formats = DT_FORMATS
        self.fields["end"].input_formats = DT_FORMATS
        self.fields["capacity"].widget.attrs.update({"min": 1, "max": 500})


class ShiftEditForm(forms.Form):
    title = forms.CharField(max_length=120)
    zone = forms.ModelChoiceField(Zone.objects.all())
    capacity = forms.IntegerField(min_value=1, max_value=500)


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "body", "zone"]
        widgets = {"body": forms.Textarea(attrs={"rows": 2})}
        labels = {"zone": "Zone (optional)"}
