from django.contrib import admin

from brands.models import Brand


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    """Admins only (the default: owners get no Brand permissions)."""
    list_display = ["name", "host", "accent", "accent_dark", "topbar", "updated_at"]
    search_fields = ["name", "host"]
    filter_horizontal = ["owners"]
