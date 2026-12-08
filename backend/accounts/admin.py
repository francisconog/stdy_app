from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.core.exceptions import ValidationError

from accounts import passwords
from accounts.models import Education, Profile, TargetExam, User


class AddUserForm(AdminUserCreationForm):
    """A new account without a password by default: its owner sets one through the e-mailed link."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["usable_password"].initial = "false"
        self.fields["usable_password"].help_text = (
            "Disabled (the usual): the account's e-mail gets a link to set the password, valid for 3 days, on the "
            "address this admin is open on (open it on the teacher's address for their students). Enabled: type "
            "a password here and pass it on yourself.")

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("set_usable_password", True) and not cleaned.get("email"):
            raise ValidationError({"email": "Without a password, the account needs an e-mail for its link."})
        return cleaned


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
    add_fieldsets = [(None, {"classes": ["wide"],
                             "fields": ["username", "email", "role", "usable_password", "password1", "password2"]})]
    add_form = AddUserForm
    actions = ["send_password_link"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change and not obj.has_usable_password() and obj.email:
            passwords.send(request, obj, invitation=True)
            self.message_user(request, f"The set-password e-mail was sent to {obj.email}.")

    @admin.action(description="Send the set-password e-mail")
    def send_password_link(self, request, queryset):
        """Again (an expired link, a corrected address), or to reset a password: a new account's e-mail is the
        invitation, an account with a password gets the forgotten-password one."""
        sent = skipped = 0
        for user in queryset:
            if user.is_active and user.email:
                passwords.send(request, user, invitation=not user.has_usable_password())
                sent += 1
            else:
                skipped += 1
        self.message_user(request, f"Sent to {sent} account(s).")
        if skipped:
            self.message_user(request, f"{skipped} skipped: inactive or without an e-mail.", messages.WARNING)
