from django.apps import AppConfig


class QuizligaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'quizliga'
    verbose_name = "Quizliga"

    def ready(self):
        from . import signals  # noqa: F401  (connects the recompute signals)
