from django import forms

from .models import Room, RoomType


class RoomTypeForm(forms.ModelForm):
    class Meta:
        model = RoomType
        fields = ["name", "description", "base_price", "capacity", "image"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class RoomForm(forms.ModelForm):
    # Operational status is changed through housekeeping.services.set_room_status
    # so that every change is logged. It is intentionally not editable here.
    class Meta:
        model = Room
        fields = ["number", "floor", "room_type", "price_override", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean_number(self):
        return self.cleaned_data["number"].strip()


class RoomStatusForm(forms.Form):
    status = forms.ChoiceField(choices=Room.Status.choices)
    note = forms.CharField(max_length=200, required=False)
