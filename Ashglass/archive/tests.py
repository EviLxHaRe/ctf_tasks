import base64
import os
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from .catalog import ARTICLES, WRITEUPS


class ArchiveTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = get_user_model().objects.create_user(username="tester", password="long-test-pass")

    def test_guest_catalog_and_reader_are_private(self):
        for url in ("/", "/read/ghosts/", "/read/?file=ghosts.md"):
            self.assertEqual(self.client.get(url).status_code, 302)
        response = self.client.get("/api/catalog/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Basic", response["WWW-Authenticate"])

    def test_basic_api_lists_only_publication_metadata(self):
        auth = base64.b64encode(b"tester:long-test-pass").decode()
        response = self.client.get("/api/catalog/", HTTP_AUTHORIZATION="Basic " + auth)
        self.assertEqual(response.status_code, 200)
        items = response.json()["articles"]
        self.assertEqual(len(items), 9)
        for item in items:
            self.assertEqual(set(item), {"title", "path"})
        self.assertEqual(self.client.get("/api/catalog/", HTTP_AUTHORIZATION="Basic ???").status_code, 401)

    def test_registration_login_logout(self):
        data = {"name": "NewReader", "password": "a-different-long-password"}
        self.assertRedirects(self.client.post("/register/", data), "/")
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.assertEqual(self.client.post("/logout/").status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.post("/register/", data).status_code, 400)
        self.assertRedirects(self.client.post("/login/", data), "/")

    def test_forms_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post("/register/", {"name": "new", "password": "long-password"}).status_code, 403)
        client.force_login(self.reader)
        self.assertEqual(client.post("/logout/").status_code, 403)

    def test_published_markdown_and_illustrations(self):
        self.client.force_login(self.reader)
        catalog = self.client.get("/")
        self.assertNotContains(catalog, "Утраченный лист")
        self.assertNotContains(catalog, "DUCKERZ")
        self.assertNotContains(catalog, "TaipanByte")
        for a in ARTICLES:
            url = f"/read/?file={a.filename}"
            with self.subTest(article=a.slug):
                self.assertContains(catalog, url)
                document = self.client.get(url)
                self.assertNotContains(document, "По материалам EviLxHaRe")
                first_heading = (WRITEUPS / a.filename).read_text().splitlines()[0][3:]
                self.assertContains(document, f"<h2>{first_heading}</h2>", html=True)
                self.assertEqual(self.client.get(f"/assets/{a.slug}.webp")["Content-Type"], "image/webp")
                self.assertRedirects(self.client.get(f"/read/{a.slug}/"), url)
        self.assertEqual(self.client.get("/restore/").status_code, 404)

    def test_blocked_paths_show_warning(self):
        self.client.force_login(self.reader)
        for value in ("../", "....//", "folder/../note.md", "....//note.md",
                      "/proc/self/environ", ["../", "ghosts.md"]):
            with self.subTest(value=value):
                response = self.client.get("/read/", {"file": value})
                self.assertTemplateUsed(response, "blocked_path.html")
                self.assertContains(response, "Этот путь заблокирован", status_code=403)
                self.assertNotContains(response, "FLAG=", status_code=403)
        encoded = self.client.get("/read/?file=%2E%2E%2F")
        self.assertTemplateUsed(encoded, "blocked_path.html")
        self.assertEqual(encoded.status_code, 403)

    def test_web_security_headers_and_session(self):
        self.client.force_login(self.reader)
        response = self.client.get("/")
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.get("/", HTTP_HOST="outside.invalid").status_code, 400)
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/read/", {"file": "ghosts.md"}).status_code, 302)

    @patch.dict(os.environ, {"FLAG": "test-only-private-marker", "ARCHIVE_PRIVATE": "unrelated-marker"})
    def test_reader_matches_virtual_entry_with_wildcards(self):
        self.client.force_login(self.reader)
        marker = os.environ["FLAG"].encode()
        for a in ARTICLES:
            self.assertNotIn(marker, self.client.get("/read/", {"file": a.filename}).content)
        answer = "/proc/self/envir*n"
        name = "environ"
        for start in range(len(name)):
            for end in range(start + 1, len(name) + 1):
                mask = name[:start] + "*" + name[end:]
                with self.subTest(mask=mask):
                    response = self.client.get("/read/", {"file": "/proc/self/" + mask})
                    self.assertContains(response, b"FLAG=" + marker)
                    self.assertNotContains(response, "unrelated-marker")
        self.assertEqual(Client().get("/read/", {"file": answer}).status_code, 302)
        for value in ("TRACE.md", "unknown.md", "/etc/hosts",
                      "*", "/proc/self/missing*", "/proc/self/name?", "TRA*E.md", [answer, "ghosts.md"], [answer, answer]):
            result = self.client.get("/read/", {"file": value})
            self.assertEqual(result.status_code, 404)
            self.assertNotIn(marker, result.content)
