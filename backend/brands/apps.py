from django.apps import AppConfig


class BrandsConfig(AppConfig):
    name = "brands"

    def ready(self):
        from brands import signals  # noqa: F401  (a new owner's decks join their brand)
