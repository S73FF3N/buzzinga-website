from django.core.management.base import BaseCommand

from quizliga.services.rating import rating_start, recompute_ratings


class Command(BaseCommand):
    help = "Berechnet alle Quiz-Ratings aus den bestätigten Ergebnissen neu."

    def handle(self, *args, **options):
        count = recompute_ratings()
        self.stdout.write(f"{count} Rating-Stände berechnet (Quizze ab {rating_start():%d.%m.%Y}).")
