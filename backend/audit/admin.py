from django.contrib import admin

from audit.models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    """Security events, for admins only (owners have no permission on them), and read-only: nobody adds, changes
    or deletes one here (the app's database user can't either)."""
    list_display = ["at", "kind", "username", "ip", "detail"]
    list_filter = ["kind"]
    search_fields = ["username", "ip"]
    date_hierarchy = "at"
    fields = readonly_fields = ["at", "kind", "user_id", "username", "ip", "detail"]
    list_per_page = 100

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def lookup_allowed(self, lookup, value, request=None):
        return lookup in ("ip", "username") or super().lookup_allowed(lookup, value, request)
