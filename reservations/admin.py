from django.contrib import admin

from .models import Reservation


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("guest", "room", "check_in", "check_out", "status", "total_price")
    list_filter = ("status", "check_in")
    search_fields = ("guest__first_name", "guest__last_name", "room__number")
    list_select_related = ("guest", "room")
