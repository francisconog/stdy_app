"""A teacher's materials (subscription level 2): texts she writes in Word, read in the app chapter by chapter.

A material is uploaded as a .docx in the teacher's area and converted to chapters (materials/convert.py); each
upload is a version, kept with its file. The first is applied at once; a later one is a preview of what it
changes, chapter by chapter, until its owner applies it (or drops it). Students read the current version.

Who sees what (the only gate: `listed_to` and `readable_by`): its owner and admins, always; anyone else, a
published material of a teacher whose catalog they have, if its license may be shown to others: the title at
any level, the text from level 2 (`AccessGrant.Level.MATERIALS`). Once published, a material stays published:
students are never cut off by what their teacher does.
"""
from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from content.models import AccessGrant, License


class MaterialQuerySet(models.QuerySet):
    def _rule(self, user, level: int):
        if not (user and user.is_authenticated and user.is_active):
            return self.none()
        if user.is_superuser:
            return self
        catalog = AccessGrant.objects.active().filter(user=user, teacher=OuterRef("owner"), level__gte=level)
        return self.filter(Q(owner=user) | Q(Exists(catalog), published_at__isnull=False,
                                             license__in=License.shareable()))

    def listed_to(self, user):
        """The materials whose titles a user sees: those they may read, and, locked, the published materials of
        the teachers whose catalog they have at a lower level."""
        return self._rule(user, AccessGrant.Level.FLASHCARDS)

    def readable_by(self, user):
        """The only way to choose which materials a user may read (API, images): their own, every one for admins,
        else a published, shareable material of a teacher whose catalog they have at level 2 or above."""
        return self._rule(user, AccessGrant.Level.MATERIALS)

    def in_brand(self, brand_id):
        """The materials a brand's host lists: its teachers'. None (the platform's own host): no filter. Not an
        access rule."""
        return self if brand_id is None else self.filter(owner__brands=brand_id)


class Material(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft (only its owner and admins see it)"
        PUBLISHED = "published", "Published"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="materials")
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    license = models.CharField(max_length=20, choices=License.choices, default=License.PRIVATE,
                               help_text="Private: only its owner and admins read it, whatever the grants. An upload "
                                         "whose owner declares the rights is sellable.")
    current = models.ForeignKey("MaterialVersion", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="+", help_text="The version students read: the latest applied.")
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = MaterialQuerySet.as_manager()

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "published_at"}
        super().save(*args, **kwargs)


class MaterialVersion(models.Model):
    """One upload of a material's .docx, and the PDF exported from it (optional, added with it or later). A pending
    version is a preview its owner applies or drops; an applied one is numbered and kept with its files, which its
    owner can download."""

    class Status(models.TextChoices):
        PENDING = "pending", "Preview, not applied"
        APPLIED = "applied", "Applied"

    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveSmallIntegerField(null=True, blank=True, help_text="1, 2, …; given when applied.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)
    applied_at = models.DateTimeField(null=True, blank=True)
    based_on = models.PositiveSmallIntegerField(null=True, blank=True,
                                                help_text="The material's version when previewed: applying is "
                                                          "refused if another one came in between.")
    document = models.CharField(max_length=300, help_text="The .docx, relative to INGEST_DATA_DIR.")
    pdf = models.CharField(max_length=300, blank=True, help_text="The PDF its owner exported from the same document, "
                           "relative to INGEST_DATA_DIR; students download it with their name on every page. "
                           "Empty: none yet.")
    pdf_pages = models.PositiveIntegerField(default=0)
    words = models.PositiveIntegerField(default=0)
    changes = models.JSONField(default=dict, blank=True,
                               help_text='{"counts": {unchanged, changed, new, removed}, "chapters": {kind: [title]}}')
    warnings = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]
        constraints = [models.UniqueConstraint(fields=["material", "number"], name="unique_material_version")]

    def __str__(self) -> str:
        return f"{self.material} v{self.number or '?'}"


class Chapter(models.Model):
    """A chapter of a version: a Heading 1 of the document and what follows it, as Markdown."""
    version = models.ForeignKey(MaterialVersion, on_delete=models.CASCADE, related_name="chapters")
    position = models.PositiveSmallIntegerField()
    key = models.CharField(max_length=80, help_text="From the title, unique in the version: reading positions "
                                                    "follow it from one version to the next.")
    title = models.CharField(max_length=300)
    body = models.TextField(help_text="Markdown; images as img/<name>.")
    words = models.PositiveIntegerField(default=0)
    headings = models.JSONField(default=list, blank=True, help_text="Its Heading 2 titles.")

    class Meta:
        ordering = ["version", "position"]
        constraints = [models.UniqueConstraint(fields=["version", "key"], name="unique_chapter_key")]

    def __str__(self) -> str:
        return self.title


def image_path(image: "MaterialImage", filename: str) -> str:
    return f"materials/{image.version.material_id}/{image.version_id}/{filename}"


class MaterialImage(models.Model):
    version = models.ForeignKey(MaterialVersion, on_delete=models.CASCADE, related_name="images")
    name = models.CharField(max_length=100, help_text="As linked in the chapters: img/<name>.")
    file = models.FileField(upload_to=image_path)
    digest = models.CharField(max_length=16, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "name"], name="unique_material_image")]

    @property
    def url(self) -> str:
        return f"{self.file.url}?v={self.digest}" if self.digest else self.file.url


class ReadingPosition(models.Model):
    """Where a student stopped in a material: a chapter (by key) and how far into it (0–1)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reading_positions")
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="positions")
    chapter = models.CharField(max_length=80)
    fraction = models.FloatField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "material"], name="unique_reading_position")]
