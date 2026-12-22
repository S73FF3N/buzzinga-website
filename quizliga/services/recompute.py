"""Rebuild all derived data (ratings, then XP, badges and crowns) once per transaction."""

from django.db import transaction

from . import progress, rating, stakes


@transaction.atomic
def recompute_all():
    stakes.settle()  # decided tips, bounties and wishes feed into the badges
    snapshots = rating.recompute_ratings()
    entries = progress.recompute_progress()
    return snapshots, entries


def _recompute_after_commit():
    recompute_all()


def schedule_recompute():
    """Recompute once when the current transaction commits (right away outside a transaction).

    Saving a result with its teams fires many signals; this collapses them into one recompute.
    """
    connection = transaction.get_connection()
    if any(entry[1] is _recompute_after_commit for entry in connection.run_on_commit):
        return
    transaction.on_commit(_recompute_after_commit)
