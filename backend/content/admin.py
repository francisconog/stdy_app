"""Admin screens. Admins (superusers) see everything. Content owners see only the screens below that are
`OwnerScoped`, and in them only rows of their own decks: Decks (rename, publish, archive, upload), their cards
(read-only) and the access they've given (add only: revoking is for admins). Owners have no Django model
permissions at all, so every other screen, users included, stays hidden from them."""
from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.options import ActionLocation
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone

from audit.events import record
from audit.models import Kind
from content.decks import UploadError, upload_anki_deck
from content.models import (AccessGrant, Course, DeckStatus, DeckVersion, Exam, ExamBoard, ExamEdition, Field,
                            Figure, ItemType, Label, Question, Subject)

# Editing these in the admin locks the question: re-imports won't overwrite them
QUESTION_CONTENT_FIELDS = {"stem", "alternatives", "items", "answer", "annulled", "kind", "group", "exam_section"}


class NamesMixin:
    @admin.display(description="name (en)")
    def name_en(self, obj):
        return obj.name("en")

    @admin.display(description="name (pt)")
    def name_pt(self, obj):
        return obj.name("pt")


@admin.register(Field)
class FieldAdmin(NamesMixin, admin.ModelAdmin):
    list_display = ["id", "name_en", "name_pt", "exam_section"]


@admin.register(Course)
class CourseAdmin(NamesMixin, admin.ModelAdmin):
    list_display = ["id", "name_en", "name_pt", "field"]
    list_filter = ["field"]
    search_fields = ["id", "names"]


@admin.register(Subject)
class SubjectAdmin(NamesMixin, admin.ModelAdmin):
    list_display = ["id", "name_en", "name_pt", "course"]
    list_filter = ["course__field", "course"]
    search_fields = ["id", "names"]
    filter_horizontal = ["requires"]


@admin.register(ExamBoard)
class ExamBoardAdmin(admin.ModelAdmin):
    list_display = ["slug", "name", "full_name", "url"]
    search_fields = ["slug", "name", "full_name"]


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ["slug", "title", "language", "item_type", "board"]
    list_editable = ["board"]


def is_admin(request) -> bool:
    return request.user.is_active and request.user.is_superuser


def is_owner(request) -> bool:
    return getattr(request.user, "is_owner", False)


class OwnerScoped:
    """Admins: everything, as usual. Content owners: only rows whose `owner_lookup` is them, and only what the
    admin class allows them (view by default; change/add/delete are admin-only unless overridden). Anyone else:
    nothing. Object pages go through get_queryset, so another owner's row is "not found", never shown."""
    owner_lookup = "owner"
    owner_list_filter: list = []  # filters listing other owners' decks (e.g. by edition) would leak their names

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_admin(request):
            return qs
        return qs.filter(**{self.owner_lookup: request.user}) if is_owner(request) else qs.none()

    def owns(self, request, obj) -> bool:
        return obj is None or self.get_queryset(request).filter(pk=obj.pk).exists()

    def get_list_filter(self, request):
        return super().get_list_filter(request) if is_admin(request) else self.owner_list_filter

    def has_module_permission(self, request):
        return is_admin(request) or is_owner(request)

    def has_view_permission(self, request, obj=None):
        if is_admin(request):
            return super().has_view_permission(request, obj)
        return is_owner(request) and self.owns(request, obj)

    def has_change_permission(self, request, obj=None):
        return is_admin(request) and super().has_change_permission(request, obj)

    def has_add_permission(self, request, *args):
        return is_admin(request) and super().has_add_permission(request, *args)

    def has_delete_permission(self, request, obj=None):
        return is_admin(request) and super().has_delete_permission(request, obj)


class DeckUploadForm(forms.Form):
    deck = forms.ModelChoiceField(queryset=ExamEdition.objects.none(), required=False,
                                  empty_label="— a new deck —",
                                  help_text="To update a deck you uploaded before, choose it. The new version "
                                            "replaces the deck: cards keep their numbers, so students keep their "
                                            "progress; edits made here are overwritten; cards it no longer has are "
                                            "hidden (their history is kept).")
    title = forms.CharField(max_length=200, required=False,
                            help_text="Leave empty to use the deck's name in Anki (e.g. \"Criminologia\").")
    file = forms.FileField(label="Anki package (.apkg)",
                           help_text="In Anki: File > Export, \"Anki Deck Package\", with \"Support older Anki "
                                     "versions\" checked.")
    rights = forms.BooleanField(label="I hold the rights to this content and may publish it here")

    def __init__(self, *args, decks, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["deck"].queryset = decks  # validated server-side: only decks this user may update


class DeckVersionInline(admin.TabularInline):
    """A deck's history (uploads of its .apkg): read-only; previews are applied or cancelled in the teacher's
    area."""
    model = DeckVersion
    extra = 0
    fields = readonly_fields = ["number", "status", "uploaded_by", "uploaded_at", "applied_at", "package", "changes"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ExamEdition)
class ExamEditionAdmin(OwnerScoped, admin.ModelAdmin):
    """Exam editions and flashcard decks: "Decks" in the admin."""
    list_display = ["__str__", "exam", "edition", "board", "owner", "brand", "status", "n_questions", "license",
                    "imported_at"]
    list_filter = ["exam", "status", "license", "owner", "brand", "board"]
    owner_list_filter = ["status"]
    readonly_fields = ["imported_at", "published_at"]
    inlines = [DeckVersionInline]
    change_list_template = "admin/content/examedition/change_list.html"
    OWNER_EDITABLE = ["title", "status", "board"]

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) or (is_owner(request) and self.owns(request, obj))

    def get_fields(self, request, obj=None):
        if is_admin(request):
            return super().get_fields(request, obj)
        return [*self.OWNER_EDITABLE, "exam", "edition", "n_questions", "license", "imported_at", "published_at"]

    def get_readonly_fields(self, request, obj=None):
        if is_admin(request):
            return self.readonly_fields
        return ["exam", "edition", "n_questions", "license", "imported_at", "published_at"]

    # --- upload ---
    def get_urls(self):
        return [path("upload/", self.admin_site.admin_view(self.upload_view), name="content_examedition_upload"),
                *super().get_urls()]

    def uploadable_decks(self, request):
        decks = ExamEdition.objects.filter(exam__item_type=ItemType.FLASHCARD)
        return decks if is_admin(request) else decks.filter(owner=request.user)

    def upload_view(self, request):
        if not (is_admin(request) or is_owner(request)):
            raise PermissionDenied
        decks = self.uploadable_decks(request)
        form = DeckUploadForm(request.POST or None, request.FILES or None, decks=decks)
        if request.method == "POST" and form.is_valid():
            file = form.cleaned_data["file"]
            try:
                result = upload_anki_deck(file, owner=request.user,
                                          title=form.cleaned_data["title"], deck=form.cleaned_data["deck"])
            except UploadError as e:
                record(Kind.UPLOAD_REJECTED, request, file=file.name, size=file.size, reason=str(e), via="admin")
                form.add_error("file", str(e))
            else:
                record(Kind.DECK_UPLOADED, request, deck=result.edition.pk, name=str(result.edition),
                       created=result.created, cards=result.cards, file=file.name, size=file.size, via="admin")
                state = "created as a draft: publish it when it's ready" if result.created else "updated"
                messages.success(request, f"{result.edition}: {result.cards} cards, {state}.")
                for warning in result.warnings[:20]:
                    messages.warning(request, warning)
                return redirect(reverse("admin:content_examedition_change", args=[result.edition.pk]))
        context = {**self.admin_site.each_context(request), "title": "Upload an Anki deck", "form": form,
                   "opts": self.model._meta}
        return TemplateResponse(request, "admin/content/examedition/upload.html", context)


class FigureInline(admin.TabularInline):
    model = Figure
    extra = 0
    fields = ["ref", "file", "caption", "position"]


class LabelInline(admin.StackedInline):
    model = Label
    extra = 0
    autocomplete_fields = ["subject"]
    filter_horizontal = ["secondary_subjects"]
    readonly_fields = ["labeled_by", "source", "prompt_version", "taxonomy_version", "rationale", "updated_at"]


@admin.register(Question)
class QuestionAdmin(OwnerScoped, admin.ModelAdmin):
    """Owners: their own cards, read-only (their default explanations are edited in the app)."""
    owner_lookup = "edition__owner"
    owner_list_filter = ["kind", "annulled"]
    list_display = ["uid", "edition", "number", "kind", "subject", "confidence", "effective_license", "annulled", "locked"]
    list_filter = ["edition__exam", "edition", "kind", "annulled", "locked", "license", "label__confidence",
                   "label__subject__course__field"]
    search_fields = ["uid", "stem"]
    list_select_related = ["edition", "label"]
    readonly_fields = ["uid", "content_hash", "updated_at"]
    inlines = [LabelInline, FigureInline]

    @admin.display(ordering="label__subject")
    def subject(self, obj):
        return getattr(getattr(obj, "label", None), "subject_id", None)

    @admin.display(ordering="label__confidence")
    def confidence(self, obj):
        return getattr(getattr(obj, "label", None), "confidence", None)

    def save_model(self, request, obj, form, change):
        if change and QUESTION_CONTENT_FIELDS & set(form.changed_data):
            obj.locked = True
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        # a label edited here is a human decision that imports must keep
        for f in formset.forms:
            if formset.model is Label and f.has_changed():
                f.instance.source, f.instance.labeled_by = Label.Source.APP, "human"
        super().save_formset(request, form, formset, change)


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    list_display = ["question", "subject", "confidence", "labeled_by", "source", "updated_at"]
    list_filter = ["confidence", "source", "labeled_by", "subject__course__field"]
    search_fields = ["question__uid", "subject__id"]
    autocomplete_fields = ["subject"]
    filter_horizontal = ["secondary_subjects"]

    def save_model(self, request, obj, form, change):
        obj.source, obj.labeled_by = Label.Source.APP, "human"
        super().save_model(request, obj, form, change)


class OwnerGrantForm(forms.ModelForm):
    """For owners: the student by exact username or e-mail (owners can't browse the user list), and either their
    whole catalog at a level (no deck chosen) or one of their own decks that isn't archived."""
    student = forms.CharField(help_text="The student's exact username or e-mail.")

    class Meta:
        model = AccessGrant
        fields = ["student", "edition", "level", "expires_at"]
        help_texts = {"edition": "Empty: your whole catalog, at the level below. One deck: flashcards only."}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.fields["edition"].queryset = ExamEdition.objects.filter(owner=owner).exclude(status=DeckStatus.ARCHIVED)
        self.fields["level"].required = False  # empty: flashcards

    def clean_level(self):
        return self.cleaned_data.get("level") or AccessGrant.Level.FLASHCARDS

    def clean_student(self):
        value = self.cleaned_data["student"].strip()
        user = get_user_model().objects.filter(Q(username=value) | Q(email__iexact=value), is_active=True).first()
        if user is None:
            raise forms.ValidationError("No active account with that username or e-mail.")
        return user

    def clean(self):
        data = super().clean()
        user, edition, level = data.get("student"), data.get("edition"), data.get("level")
        if edition is None:  # her catalog
            self.instance.teacher = self.owner
        elif level and level != AccessGrant.Level.FLASHCARDS:
            raise forms.ValidationError("One deck's access is flashcards only: leave the deck empty to give your "
                                        "catalog at a level.")
        active = AccessGrant.objects.active().filter(user=user)
        if user and edition and active.filter(edition=edition).exists():
            raise forms.ValidationError(f"{user} already has access to {edition}.")
        if user and edition is None and level and active.filter(teacher=self.owner, level__gte=level).exists():
            raise forms.ValidationError(f"{user} already has your catalog at this level or above.")
        return data

    def save(self, commit=True):
        self.instance.user = self.cleaned_data["student"]
        return super().save(commit)


@admin.register(AccessGrant)
class AccessGrantAdmin(OwnerScoped, admin.ModelAdmin):
    """Who has access to which catalog or deck. Owners may give access to their catalog or one of their decks;
    only admins revoke it (or change or delete grants)."""
    list_display = ["user", "teacher", "edition", "level", "source", "granted_by", "created_at", "expires_at",
                    "revoked_at", "active"]
    list_filter = ["level", "source", ("teacher", admin.RelatedOnlyFieldListFilter), "edition",
                   ("revoked_at", admin.EmptyFieldListFilter)]
    owner_list_filter = ["level", "source"]
    search_fields = ["user__username", "user__email"]
    raw_id_fields = ["user"]
    readonly_fields = ["granted_by", "created_at", "revoked_by"]
    actions = ["revoke"]

    def get_queryset(self, request):
        """Owners: the grants to their catalog and to their decks."""
        qs = admin.ModelAdmin.get_queryset(self, request)
        if is_admin(request):
            return qs
        return qs.filter(Q(teacher=request.user) | Q(edition__owner=request.user)) if is_owner(request) else qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "teacher":  # only content owners have a catalog
            kwargs["queryset"] = get_user_model().objects.filter(role="owner")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(boolean=True)
    def active(self, obj):
        return obj.is_active

    def has_add_permission(self, request, *args):
        return super().has_add_permission(request, *args) or is_owner(request)

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "source" and not settings.TESTING_GRANTS:  # production: no testing access
            kwargs["choices"] = [c for c in AccessGrant.Source.choices if c[0] != AccessGrant.Source.TESTING]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def get_form(self, request, obj=None, **kwargs):
        if is_admin(request):
            return super().get_form(request, obj, **kwargs)

        class Form(OwnerGrantForm):
            def __init__(self, *args, **kw):
                super().__init__(*args, owner=request.user, **kw)

        return Form

    def get_fields(self, request, obj=None):
        if is_admin(request) or obj is not None:
            return super().get_fields(request, obj)
        return ["student", "edition", "level", "expires_at"]

    def get_readonly_fields(self, request, obj=None):
        if is_admin(request) or obj is None:
            return self.readonly_fields
        return [f.name for f in AccessGrant._meta.fields]  # owners: viewing only

    def get_actions(self, request, action_location=ActionLocation.CHANGE_LIST):
        return super().get_actions(request, action_location) if is_admin(request) else {}

    def get_search_fields(self, request):
        # owners search by username only: searching by e-mail would confirm a student's address, which owners
        # don't see (security.md, personal data)
        return self.search_fields if is_admin(request) else ["user__username"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.granted_by = request.user
        elif "revoked_at" in form.changed_data:  # revoked (or restored) in the edit form: who did it, as the action
            obj.revoked_by = request.user if obj.revoked_at else None
        super().save_model(request, obj, form, change)
        if not change:
            self._event(Kind.GRANT_GIVEN, request, obj, expires_at=obj.expires_at, source=obj.source,
                        level=obj.level)
        elif "revoked_at" in form.changed_data and obj.revoked_at:
            self._event(Kind.GRANT_REVOKED, request, obj)

    def delete_model(self, request, obj):
        self._event(Kind.GRANT_REVOKED, request, obj, deleted=True)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for grant in queryset.select_related("user", "edition", "teacher"):
            self._event(Kind.GRANT_REVOKED, request, grant, deleted=True)
        super().delete_queryset(request, queryset)

    @staticmethod
    def _event(kind, request, grant, **detail):
        record(kind, request, grant=grant.pk, deck=grant.edition_id, catalog=grant.teacher_id, name=grant.target,
               student=grant.user.username, via="admin", **detail)

    @admin.action(description="Revoke access")
    def revoke(self, request, queryset):
        if not is_admin(request):
            raise PermissionDenied
        active = list(queryset.filter(revoked_at__isnull=True).select_related("user", "edition", "teacher"))
        n = AccessGrant.objects.filter(pk__in=[g.pk for g in active]).update(revoked_at=timezone.now(),
                                                                           revoked_by=request.user)
        for grant in active:
            self._event(Kind.GRANT_REVOKED, request, grant)
        messages.success(request, f"{n} access grant(s) revoked.")
