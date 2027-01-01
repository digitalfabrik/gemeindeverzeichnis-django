"""
Tests for the admin import views, the division hierarchy and its stored sums
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from .aggregates import recalculate_aggregates
from .models import AdministrativeDivision, ZipCode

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


class ReverseProxyTest(TestCase):
    """
    The reverse proxy ends TLS and tells Django about it with a header
    """
    def login(self, forwarded_proto):
        """
        Log in like a browser on an https page behind the proxy
        """
        get_user_model().objects.create_superuser("admin", password="x")
        client = Client(enforce_csrf_checks=True, headers={
            "host": "localhost", "x-forwarded-proto": forwarded_proto})
        client.get("/admin/login/")
        return client.post("/admin/login/", {
            "username": "admin", "password": "x", "next": "/admin/",
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        }, headers={"origin": "https://localhost"})

    def test_login_over_https(self):
        self.assertRedirects(self.login("https"), "/admin/", fetch_redirect_response=False)

    def test_login_with_repeated_header(self):
        # nginx sends the header twice, Django joins the values
        self.assertRedirects(self.login("https,https"), "/admin/", fetch_redirect_response=False)

    def test_api_links_use_https(self):
        response = self.client.get("/api/", headers={"x-forwarded-proto": "https"})
        self.assertTrue(response.json()["zip_codes"].startswith("https://"))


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


class StoredAggregatesTest(TestCase):
    """
    The accumulated values are stored, the API must not walk the hierarchy
    """
    API = "/api/administrative_divisions/"

    def build(self, municipalities):
        """
        State -> county -> municipalities with one inhabitant and zip code each
        """
        state = AdministrativeDivision.objects.create(
            ags="s", division_category=10, division_type=10)
        county = AdministrativeDivision.objects.create(
            ags="c", division_category=40, division_type=40, parent=state)
        for number in range(municipalities):
            municipality = AdministrativeDivision.objects.create(
                ags="m%d" % number, division_category=60, division_type=60, parent=county,
                citizens_total=1, citizens_female=1, citizens_male=0, area=1.5)
            ZipCode.objects.create(zip_code="%05d" % number,
                                   administrative_division=municipality)
        recalculate_aggregates()
        return state

    def test_values_are_accumulated(self):
        state = self.build(3)
        data = self.client.get("%s%d/" % (self.API, state.id)).json()
        self.assertEqual(data["citizens_accumulated"], {"total": 3, "female": 3, "male": 0})
        self.assertEqual(data["area_accumulated"], 4.5)
        self.assertEqual(data["zip_codes"], ["00000", "00001", "00002"])
        self.assertEqual(len(data["children"]), 1)
        data = self.client.get(self.API + "?ags=m1").json()["results"][0]
        self.assertEqual(data["citizens_accumulated"], {"total": 1, "female": 1, "male": 0})
        self.assertEqual(data["area_accumulated"], 1.5)
        self.assertEqual(data["zip_codes"], ["00001"])

    def test_queries_do_not_grow_with_the_hierarchy(self):
        state = self.build(40)
        # list: count, page, children / detail: object, children
        with self.assertNumQueries(3):
            self.assertEqual(self.client.get(self.API).status_code, 200)
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get("%s%d/" % (self.API, state.id)).status_code, 200)

    def test_missing_values_count_as_zero(self):
        state = self.build(1)
        AdministrativeDivision.objects.create(
            ags="empty", division_category=60, division_type=60, parent=state.children.get())
        recalculate_aggregates()
        data = self.client.get("%s%d/" % (self.API, state.id)).json()
        self.assertEqual(data["citizens_accumulated"], {"total": 1, "female": 1, "male": 0})
        self.assertEqual(data["area_accumulated"], 1.5)

    def test_unchanged_divisions_are_not_written(self):
        self.build(3)
        self.assertEqual(recalculate_aggregates(), 0)

    def test_loop_in_existing_data_terminates(self):
        state = self.build(2)
        county = state.children.get()
        AdministrativeDivision.objects.filter(pk=state.pk).update(parent=county)
        recalculate_aggregates()
        self.assertEqual(self.client.get(self.API).status_code, 200)

    def test_import_and_admin_update_the_sums(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin", password="x"))
        self.client.post(BASE + "import-csv/", {"csv_file": csv_file(
            "40;44;09;1;62;;;Kreis;;;;;;;;;;;;",
            "60;60;09;1;62;0000;000;Muenchen;2,5;7;3;4;1;80331;0;0;;;0;")})
        county = AdministrativeDivision.objects.get(ags="09162")
        municipality = AdministrativeDivision.objects.get(ags="09162000")
        self.assertEqual(municipality.parent, county)
        self.assertEqual(county.citizens_accumulated, {"total": 7, "female": 3, "male": 4})
        self.assertEqual(county.area_accumulated, 2.5)

        self.client.post("/admin/gvz/zipcode/import-csv/", {"csv_file": SimpleUploadedFile(
            "zip.csv", b"osm_id,ags,ort,plz,landkreis,bundesland\n1,09162000,M,80331,,\n")})
        county.refresh_from_db()
        self.assertEqual(county.zip_codes, ["80331"])

        response = self.client.post("/admin/gvz/zipcode/add/", {
            "zip_code": "80333", "administrative_division": municipality.id})
        self.assertEqual(response.status_code, 302)
        county.refresh_from_db()
        self.assertEqual(county.zip_codes, ["80331", "80333"])

        self.client.post("/admin/gvz/administrativedivision/%d/delete/" % municipality.id,
                         {"post": "yes"})
        county.refresh_from_db()
        self.assertEqual(county.zip_codes, [])
        self.assertEqual(county.citizens_accumulated, {"total": 0, "female": 0, "male": 0})
