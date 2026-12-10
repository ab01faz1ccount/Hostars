from django import template

from accounts.persian import format_toman, jalali_format

register = template.Library()


@register.filter
def jdate(value, fmt="j F Y"):
    """{{ reservation.check_in|jdate:"j F Y" }} -> 18 آذر 1405"""
    return jalali_format(value, fmt)


@register.filter
def toman(value):
    """{{ room.price_per_night|toman }} -> 1٬500٬000 تومان"""
    return format_toman(value)
