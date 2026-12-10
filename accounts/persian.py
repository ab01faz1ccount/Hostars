"""
Persian helpers: Jalali (Solar Hijri) dates, digit handling and money formatting.

All Jalali conversion is done with the `jdatetime` package. Values are always stored as
normal Gregorian dates and datetimes in the database; only the display and the form
input use the Jalali calendar.
"""
import re
from datetime import date, datetime

import jdatetime
from django.utils import timezone

MONTH_NAMES = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)
# jdatetime counts the week from Saturday (0) to Friday (6).
WEEKDAY_NAMES = ("شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه")

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_DATE_PATTERN = re.compile(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})$")


def to_latin_digits(text):
    """Turn Persian and Arabic-Indic digits into 0-9 so they can be parsed."""
    return str(text).translate(_DIGITS)


def to_jalali(value):
    """Convert a date or datetime to a jdatetime.date (datetimes are first moved to local time)."""
    if isinstance(value, datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        value = value.date()
    return jdatetime.date.fromgregorian(date=value)


def jalali_format(value, fmt="j F Y"):
    """
    Format a date or datetime in the Jalali calendar with Django-style format characters:
    j d (day), n m (month number), F M (month name), Y y (year), l D (weekday name),
    H i (hour and minute of a datetime). Any other character is kept as written.
    """
    if value in (None, ""):
        return ""
    jalali = to_jalali(value)
    clock = timezone.localtime(value) if isinstance(value, datetime) and timezone.is_aware(value) else value
    parts = {
        "j": str(jalali.day), "d": f"{jalali.day:02d}", "n": str(jalali.month), "m": f"{jalali.month:02d}",
        "F": MONTH_NAMES[jalali.month - 1], "M": MONTH_NAMES[jalali.month - 1],
        "Y": str(jalali.year), "y": f"{jalali.year % 100:02d}",
        "l": WEEKDAY_NAMES[jalali.weekday()], "D": WEEKDAY_NAMES[jalali.weekday()],
    }
    if isinstance(clock, datetime):
        parts.update({"H": f"{clock.hour:02d}", "i": f"{clock.minute:02d}"})
    return "".join(parts.get(char, char) for char in fmt)


def jalali_input_string(value):
    """The text shown in a date input, for example 1405/09/18."""
    jalali = to_jalali(value)
    return f"{jalali.year:04d}/{jalali.month:02d}/{jalali.day:02d}"


def parse_date(text):
    """
    Read a date typed or picked by a person.

    Jalali dates (1405/09/18, with Persian or Latin digits and / - . separators) are the normal
    input. A Gregorian date (2026-12-09) is also accepted, so links and scripts can use ISO dates.
    Raises ValueError when the text is not a real date.
    """
    match = _DATE_PATTERN.match(to_latin_digits(text).strip())
    if not match:
        raise ValueError("not a date")
    year, month, day = (int(part) for part in match.groups())
    if year >= 1700:
        return date(year, month, day)
    return jdatetime.date(year, month, day).togregorian()


def jalali_month_start(jalali_year, jalali_month):
    """Gregorian date of the first day of a Jalali month."""
    return jdatetime.date(jalali_year, jalali_month, 1).togregorian()


def shift_jalali_month(jalali_year, jalali_month, offset):
    """(year, month) shifted by a number of Jalali months, which may be negative."""
    index = jalali_year * 12 + (jalali_month - 1) + offset
    return index // 12, index % 12 + 1


def format_toman(value):
    """1500000 -> '1٬500٬000 تومان' (digits become Persian through the Persian-digit font)."""
    if value in (None, ""):
        return ""
    amount = int(round(float(value)))
    return f"{amount:,}".replace(",", "٬") + " تومان"
