from django.contrib import admin

from materials.models import Material


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    """Admins only (the default: owners get no Material permissions): the license, which decides whether students
    may read a material. Teachers upload, rename and publish theirs in the app; versions are applied there."""
    list_display = ["title", "owner", "status", "license", "current", "created_at", "published_at"]
    list_filter = ["status", "license"]
    search_fields = ["title", "owner__username"]
    fields = ["title", "owner", "status", "license", "current", "created_at", "published_at"]
    readonly_fields = ["owner", "status", "current", "created_at", "published_at"]

    def has_add_permission(self, request):
        return False  # a material starts as an upload, in the teacher's area

    def has_delete_permission(self, request, obj=None):
        return False  # its students keep it; deleting would also leave its files behind
