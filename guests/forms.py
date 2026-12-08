from django import forms

from .models import Guest


class GuestForm(forms.ModelForm):
    class Meta:
        model = Guest
        fields = ["first_name", "last_name", "email", "phone", "national_id", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        cleaned = super().clean()
        # Staff need a way to reach the guest about their stay.
        if not cleaned.get("email") and not cleaned.get("phone"):
            raise forms.ValidationError("Enter at least an email address or a phone number.")
        return cleaned
