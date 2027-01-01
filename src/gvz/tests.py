"""
Tests for the admin import views and the division hierarchy
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from .models import AdministrativeDivision

BASE = "/admin/gvz/administrativedivision/"
HEADER = "Satzart;Textkennzeichen"
ROW = "60;60;09;1;62;{vb};000;{name};1;1;1;0;1;80331;0;0;;;0;"


def csv_file(*rows):
    """
    Build an upload from CSV rows
    """
    return SimpleUploadedFile("gvz.csv", "\n".join((HEADER,) + rows).encode())


class AdminViewPermissionTest(TestCase):
    """
    The custom admin views must not be reachable without permission
    """
    urls = [
        BASE + "import-csv/",
        BASE + "crawl-contact-addresses/",
        "/admin/gvz/zipcode/import-csv/",
    ]

    def test_anonymous_is_sent_to_login(self):
        for url in self.urls:
            for response in (self.client.get(url), self.client.post(url)):
                self.assertEqual(response.status_code, 302, url)
                self.assertTrue(response["Location"].startswith("/admin/login/"), url)

    def test_anonymous_upload_changes_nothing(self):
        self.client.post(BASE + "import-csv/",
                         {"csv_file": csv_file(ROW.format(vb="0000", name="x"))})
        self.assertEqual(AdministrativeDivision.objects.count(), 0)

    def test_staff_without_permission_is_denied(self):
        user = get_user_model().objects.create_user("staff", password="x", is_staff=True)
        self.client.force_login(user)
        for url in self.urls:
            self.assertEqual(self.client.post(url).status_code, 403, url)
        self.assertEqual(self.client.get(self.urls[0]).status_code, 403)

    def test_crawl_rejects_get(self):
        user = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(user)
        self.assertEqual(self.client.get(BASE + "crawl-contact-addresses/").status_code, 405)

    def test_superuser_can_import(self):
        user = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(user)
        self.assertEqual(self.client.get(BASE + "import-csv/").status_code, 200)
        self.assertEqual(self.client.get(BASE).status_code, 200)
        response = self.client.post(
            BASE + "import-csv/",
            {"csv_file": csv_file(ROW.format(vb="0000", name="Muenchen"))})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AdministrativeDivision.objects.get(ags="09162000").name, "Muenchen")


class HierarchyCycleTest(TestCase):
    """
    A division must never become its own ancestor
    """
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin", password="x"))

    def test_import_ignores_self_parent(self):
        for vb in ("0000", "000"):
            self.client.post(BASE + "import-csv/",
                             {"csv_file": csv_file(ROW.format(vb=vb, name="Muenchen"))})
        division = AdministrativeDivision.objects.get(ags="09162000")
        self.assertIsNone(division.parent)
        self.assertEqual(
            self.client.get("/api/administrative_divisions/%d/" % division.id).status_code, 200)
        self.assertEqual(self.client.get("/api/administrative_divisions/").status_code, 200)

    def test_import_ignores_longer_cycle(self):
        # A gets parent B, then B is re-imported with parent A
        self.client.post(BASE + "import-csv/", {"csv_file": csv_file(
            "60;60;;;;;B;B;1;1;1;0;1;;0;0;;;0;",
            "60;60;;;;B;A;A;1;1;1;0;1;;0;0;;;0;",
            "60;60;;;;A;B;B;1;1;1;0;1;;0;0;;;0;")})
        first = AdministrativeDivision.objects.get(ags="A")
        second = AdministrativeDivision.objects.get(ags="B")
        self.assertEqual(first.parent, second)
        self.assertIsNone(second.parent)
        self.assertEqual(self.client.get("/api/administrative_divisions/").status_code, 200)

    def test_clean_rejects_cycle(self):
        first = AdministrativeDivision.objects.create(
            ags="1", division_category=60, division_type=60)
        second = AdministrativeDivision.objects.create(
            ags="2", division_category=60, division_type=60, parent=first)
        first.parent = second
        with self.assertRaises(ValidationError):
            first.clean()
        first.parent = first
        with self.assertRaises(ValidationError):
            first.clean()
