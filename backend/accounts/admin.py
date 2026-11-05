from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from accounts.models import Education, Profile, TargetExam, User


class ProfileInline(admin.StackedInline):
    """Personal data: on the user's screen only, which only admins can open."""
    model = Profile
    can_delete = False
    readonly_fields = ["time_zone", "updated_at"]
    fieldsets = [
        (None, {"fields": ["full_name", "preferred_name", "birth_date", "phone"]}),
        ("Address", {"fields": ["postal_code", "street", "number", "complement", "district", "city", "state"]}),
        ("Goals", {"fields": ["goals", "daily_goal"]}),
        (None, {"fields": ["time_zone", "updated_at"]}),
    ]


class EducationInline(admin.TabularInline):
    model = Education
    extra = 0


class TargetExamInline(admin.TabularInline):
    model = TargetExam
    extra = 0


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admins only (owners have no permission on users). The role decides admin access: is_staff and
    is_superuser follow from it, so they're shown read-only. Untick "active" to revoke someone's access."""
    list_display = ["username", "email", "role", "is_active", "last_login", "date_joined"]
    list_filter = ["role", "is_active"]
    readonly_fields = ["is_staff", "is_superuser", "last_login", "date_joined"]
    fieldsets = [
        (None, {"fields": ["username", "password"]}),
        ("Personal info", {"fields": ["first_name", "last_name", "email"]}),
        ("Access", {"fields": ["role", "is_active", "is_staff", "is_superuser"]}),
        ("Dates", {"fields": ["last_login", "date_joined"]}),
    ]
    inlines = [ProfileInline, EducationInline, TargetExamInline]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["username", "email", "role", "password1", "password2"]})]
