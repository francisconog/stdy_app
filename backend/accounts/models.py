from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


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
    (attempts, FSRS state, mastery) points here. Add profile fields here when needed."""
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)

    objects = Manager()

    def save(self, *args, **kwargs):
        # the role is the source of truth: admin access for owners and admins, everything for admins only
        self.is_superuser = self.role == Role.ADMIN
        self.is_staff = self.role in (Role.ADMIN, Role.OWNER)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "is_superuser", "is_staff"}
        super().save(*args, **kwargs)

    @property
    def is_owner(self) -> bool:
        return self.is_active and self.role == Role.OWNER
