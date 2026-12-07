from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "audit"
    verbose_name = "Security events"

    def ready(self):
        from audit import signals  # noqa: F401  (logins, logouts, failed logins, role changes)
