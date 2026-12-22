from django.core.management.base import BaseCommand

from quizliga.services.progress import progress_start
from quizliga.services.rating import rating_start
from quizliga.services.recompute import recompute_all


class Command(BaseCommand):
    help = "Berechnet Quiz-Ratings, XP, Badges und Kronen aus den bestätigten Ergebnissen neu."

    def handle(self, *args, **options):
        snapshots, entries = recompute_all()
        self.stdout.write(f"{snapshots} Rating-Stände (Quizze ab {rating_start():%d.%m.%Y}), "
                          f"{entries} XP-Einträge (ab {progress_start():%d.%m.%Y}).")
