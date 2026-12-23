"""Sign-in addresses for the Google login.

    python manage.py login_emails                         # report
    python manage.py login_emails --add anna anna@gmail.com
    python manage.py login_emails --sync-user-emails      # user email -> confirmed address
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from accounts import login_emails


class Command(BaseCommand):
    help = "Anmelde-Adressen (z. B. Google-Konten) prüfen und hinterlegen."

    def add_arguments(self, parser):
        parser.add_argument("--add", nargs=2, metavar=("BENUTZER", "EMAIL"),
                            help="Adresse als bestätigte Anmelde-Adresse des Kontos hinterlegen.")
        parser.add_argument("--sync-user-emails", action="store_true",
                            help="Die E-Mail jedes Kontos als bestätigte Anmelde-Adresse übernehmen, "
                                 "wo sie eindeutig ist.")

    def handle(self, *args, add=None, sync_user_emails=False, **options):
        if add:
            username, email = add
            user = get_user_model().objects.filter(username=username).first()
            if user is None:
                raise CommandError(f"Kein Konto „{username}“.")
            try:
                login_emails.add(user, email)
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages))
            self.stdout.write(self.style.SUCCESS(f"{email} ist jetzt Anmelde-Adresse von {username}."))
            return
        if sync_user_emails:
            added, skipped = login_emails.sync_user_emails()
            self.stdout.write(self.style.SUCCESS(f"{len(added)} Adressen übernommen."))
            for user in skipped:
                self.stdout.write(f"  übersprungen (Adresse mehrfach vergeben): {user.username} <{user.email}>")
            return
        data = login_emails.report()
        self.stdout.write(f"Konten ohne E-Mail: {len(data['without_email'])}")
        for user in data["without_email"]:
            self.stdout.write(f"  {user.username}")
        self.stdout.write(f"Mehrfach vergebene E-Mails: {len(data['duplicates'])}")
        for email, users in data["duplicates"].items():
            self.stdout.write(f"  {email}: {', '.join(u.username for u in users)}")
        self.stdout.write(f"Konten ohne bestätigte Anmelde-Adresse: {len(data['without_sign_in_address'])}")
        for user in data["without_sign_in_address"]:
            self.stdout.write(f"  {user.username}{f' <{user.email}>' if user.email else ''}")
