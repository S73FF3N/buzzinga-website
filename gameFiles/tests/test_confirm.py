"""Confirmation dialogs are modals (gameFiles/static/js/confirm.js), never the browser's confirm()."""

import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from gameFiles.tests.helpers import QuizFixtures
from quizliga.models import QuizPlan

ROOT = Path(settings.BASE_DIR)
NATIVE = re.compile(r"\bconfirm\(")


class NoNativeDialogsTests(TestCase):
    def test_templates_and_scripts_use_the_modal(self):
        files = [p for folder in ("gameFiles/templates", "quizliga/templates", "accounts", "templates")
                 for p in (ROOT / folder).rglob("*.html")]
        files += [ROOT / "gameFiles/static/js/play.js", ROOT / "gameFiles/static/js/live.js"]
        offenders = [str(p.relative_to(ROOT)) for p in files if NATIVE.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(offenders, [])


class ModalPagesTests(QuizFixtures, TestCase):
    def test_site_pages_load_the_modal(self):
        plan = QuizPlan.objects.create(created_by=self.users["anna"], organization=self.org, teams=[
            {"name": "A", "members": [self.users["anna"].pk], "chance": 0.5},
            {"name": "B", "members": [self.users["ben"].pk], "chance": 0.5}])
        self.client.force_login(plan.created_by)
        page = self.client.get(reverse("quizliga:plan", args=[plan.pk]))
        self.assertContains(page, "js/confirm.js")
        self.assertContains(page, 'data-confirm="Die Teams absagen? Alle Tipps werden erstattet."')
        self.assertContains(page, "data-confirm-danger")

    def test_organisation_pages_load_it_too(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("organizations:manage"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "js/confirm.js")
