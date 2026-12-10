"""Form fields and widgets that take Jalali dates and store ordinary dates and datetimes."""
import re
from datetime import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .persian import jalali_input_string, parse_date

DATE_ERROR = "تاریخ معتبر نیست. نمونه: ۱۴۰۵/۰۹/۱۸"
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


class JalaliDateInput(forms.TextInput):
    """A text input that shows a Jalali date and opens the Jalali date picker."""

    def __init__(self, attrs=None):
        base = {
            "data-jdp": "", "data-jdp-only-date": "", "autocomplete": "off",
            "placeholder": "۱۴۰۵/۰۹/۱۸", "class": "jalali-input", "inputmode": "numeric",
        }
        super().__init__({**base, **(attrs or {})})

    def format_value(self, value):
        if hasattr(value, "year"):
            return jalali_input_string(value)
        # Pre-filled values may arrive as ISO strings (for example from a link).
        if isinstance(value, str) and (match := _ISO_DATE.match(value)) and int(match.group(1)) >= 1700:
            return jalali_input_string(parse_date(value))
        return super().format_value(value)


class JalaliDateField(forms.DateField):
    widget = JalaliDateInput

    def to_python(self, value):
        if value in self.empty_values:
            return None
        if hasattr(value, "year"):
            return value.date() if isinstance(value, datetime) else value
        try:
            return parse_date(value)
        except ValueError:
            raise ValidationError(DATE_ERROR, code="invalid")


class JalaliDateTimeWidget(forms.MultiWidget):
    """Jalali date input plus a time input, rendered side by side."""

    template_name = "widgets/jalali_datetime.html"

    def __init__(self, attrs=None):
        widgets = [JalaliDateInput(), forms.TimeInput(attrs={"type": "time"}, format="%H:%M")]
        super().__init__(widgets, attrs)

    def decompress(self, value):
        if value:
            local = timezone.localtime(value) if timezone.is_aware(value) else value
            return [local.date(), local.strftime("%H:%M")]
        return [None, None]

    def value_from_datadict(self, data, files, name):
        # Also accept one combined value ("2026-12-09T14:30"), which scripts and tests send.
        if name in data and f"{name}_0" not in data:
            date_part, _, time_part = str(data[name]).replace(" ", "T").partition("T")
            return [date_part or None, time_part or None]
        return super().value_from_datadict(data, files, name)


class JalaliDateTimeField(forms.MultiValueField):
    widget = JalaliDateTimeWidget

    def __init__(self, **kwargs):
        fields = (
            JalaliDateField(),
            forms.TimeField(input_formats=["%H:%M", "%H:%M:%S"]),
        )
        super().__init__(fields=fields, require_all_fields=True, **kwargs)

    def compress(self, data_list):
        if not data_list:
            return None
        day, clock = data_list
        return timezone.make_aware(datetime.combine(day, clock))
