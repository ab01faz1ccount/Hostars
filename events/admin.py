from django.contrib import admin

from .models import Event, Venue


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ("name", "venue_type", "capacity", "is_active")
    list_filter = ("venue_type", "is_active")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "venue", "start_datetime", "end_datetime", "status")
    list_filter = ("status", "venue")
    search_fields = ("title", "organizer_name")
    list_select_related = ("venue",)
