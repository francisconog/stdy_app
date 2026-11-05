from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower


class Role(models.TextChoices):
    """What a user may do. The only thing to set on a user: Django's is_staff / is_superuser follow from it.

    - admin: the platform's administrator (superuser): sees and manages everything;
    - owner: a content owner: uploads decks, sees and manages only their own decks in the admin, and may give
      students access to them (not take it away);
    - student: studies the decks they've been given access to.
    """
    ADMIN = "admin", "Admin"
    OWNER = "owner", "Content owner"
    STUDENT = "student", "Student"


class Manager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Custom user model from day one: switching later requires rewriting migrations. Per-user data
    (attempts, FSRS state, mastery) points here. Personal data lives in `Profile`, `Education` and `TargetExam`.

    The e-mail is unique (ignoring case) when set; it will be required at sign-up. Changing it needs the password."""
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)

    objects = Manager()

    class Meta(AbstractUser.Meta):
        constraints = [models.UniqueConstraint(Lower("email"), condition=~models.Q(email=""), name="unique_email")]

    def save(self, *args, **kwargs):
        # the role is the source of truth: admin access for owners and admins, everything for admins only
        self.is_superuser = self.role == Role.ADMIN
        self.is_staff = self.role in (Role.ADMIN, Role.OWNER)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "is_superuser", "is_staff"}
        super().save(*args, **kwargs)

    @property
    def display_name(self) -> str:
        """What the app calls the user: their preferred name, else the first word of their full name, else the
        username."""
        try:
            profile = self.profile
        except Profile.DoesNotExist:
            return self.username
        return profile.preferred_name or (profile.full_name.split() or [self.username])[0]

    @property
    def is_owner(self) -> bool:
        return self.is_active and self.role == Role.OWNER


# --- personal data ----------------------------------------------------------------------------------------
# Kept out of `accounts_user` (the login table) and only reachable through /api/me (the logged-in user's own
# rows: no ids in URLs) and the admin's user screen (admins only). Everything is optional: collect only what's
# used (LGPD). CPF and a required address come with payments (checkout), not before.
BR_STATES = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE",
             "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"]


class Profile(models.Model):
    """A user's personal information, address and goals; created the first time it's read or saved."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True, related_name="profile")
    full_name = models.CharField(max_length=150, blank=True)
    preferred_name = models.CharField(max_length=60, blank=True, help_text="What the app calls the user.")
    birth_date = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True, help_text="Digits only, with area code (DDD).")
    # address (Brazil): the CEP fills the rest in the app (ViaCEP, called by the browser)
    postal_code = models.CharField(max_length=8, blank=True, help_text="CEP, 8 digits.")
    street = models.CharField(max_length=150, blank=True)
    number = models.CharField(max_length=20, blank=True)
    complement = models.CharField(max_length=100, blank=True)
    district = models.CharField(max_length=100, blank=True, help_text="Bairro.")
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=2, blank=True, choices=[(s, s) for s in BR_STATES])
    # goals
    goals = models.TextField(blank=True, help_text="What the user is studying for, in their words.")
    daily_goal = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Answers per day (home page).")
    # set automatically from the browser: "today", streaks and the activity calendar use the user's days
    time_zone = models.CharField(max_length=64, blank=True, help_text="IANA name; empty = the server's (UTC).")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user}"


class Education(models.Model):
    """One degree or course of the user's education (formação)."""

    class Level(models.TextChoices):
        HIGH_SCHOOL = "high_school", "High school"
        TECHNICAL = "technical", "Technical"
        BACHELOR = "bachelor", "Undergraduate"
        SPECIALIZATION = "specialization", "Specialization / MBA"
        MASTER = "master", "Master's"
        DOCTORATE = "doctorate", "Doctorate"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        INCOMPLETE = "incomplete", "Not completed"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="education")
    level = models.CharField(max_length=20, choices=Level.choices)
    course = models.CharField(max_length=150, blank=True)
    institution = models.CharField(max_length=150, blank=True)
    start_year = models.PositiveSmallIntegerField(null=True, blank=True)
    end_year = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Finished, or expected to finish.")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.COMPLETED)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["user", "position"]
        verbose_name_plural = "education"


class TargetExam(models.Model):
    """An exam the user is preparing for: one in the app (linked) or any other, with its date if known."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="target_exams")
    name = models.CharField(max_length=150)
    exam = models.ForeignKey("content.Exam", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             help_text="Set automatically when the name is an exam the user can see in the app.")
    date = models.DateField(null=True, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["user", "position"]
