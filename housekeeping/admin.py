from django.contrib import admin

from .models import HousekeepingLog


@admin.register(HousekeepingLog)
class HousekeepingLogAdmin(admin.ModelAdmin):
    list_display = ("room", "old_status", "new_status", "changed_by", "changed_at")
    list_filter = ("new_status",)
    list_select_related = ("room", "changed_by")
