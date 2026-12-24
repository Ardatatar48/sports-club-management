"""Logins of members and trainers: what each role can and cannot open."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_plan  # noqa: E402
from sportsclub import create_app  # noqa: E402
from sportsclub.db import seed_demo  # noqa: E402

MEMBER_PASSWORD, TRAINER_PASSWORD = "member-pass", "trainer-pass"


class RoleTests(test_plan.AppTestCase):
    """Uses the demo records: member 1 is Deniz Aksoy, trainer 1 is Burak Sezer."""

    def setUp(self):
        super().setUp()
        with self.app.app_context():
            seed_demo()
        self.login()
        self.post("/members/1/login", username="deniz", password=MEMBER_PASSWORD)
        self.post("/trainers/1/login", username="burak", password=TRAINER_PASSWORD)
        self.post("/logout")

    def log_in_as(self, username, password):
        return self.post("/login", username=username, password=password)

    def test_each_role_lands_on_its_own_page(self):
        for username, password, path in (
            ("deniz", MEMBER_PASSWORD, "/my/"), ("burak", TRAINER_PASSWORD, "/my/"),
            (test_plan.USERNAME, test_plan.PASSWORD, "/"),
        ):
            self.assertEqual(self.log_in_as(username, password).request.path, path)
            self.post("/logout")

    def test_new_login_replaces_the_earlier_one(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        self.assertIn("Burak Sezer</h1>", self.log_in_as("burak", TRAINER_PASSWORD).text)
        self.assertEqual(self.log_in_as(test_plan.USERNAME, test_plan.PASSWORD).request.path, "/")
        self.assertIn("Wrong username", self.log_in_as("deniz", "wrong-password").text)
        self.assertEqual(self.client.get("/").location, "/login")

    def test_member_sees_only_their_own_record_and_the_schedule(self):
        page = self.log_in_as("deniz", MEMBER_PASSWORD).text
        for text in ("Deniz Aksoy", "Yearly", "Morning swim", "Naz Erden"):
            self.assertIn(text, page)
        for text in ("Elif Karaca", "Mert Yal", "naz.erden@example.com"):
            self.assertNotIn(text, page)

    def test_trainer_sees_only_their_own_sessions(self):
        page = self.log_in_as("burak", TRAINER_PASSWORD).text
        self.assertIn("Basketball team practice", page)
        self.assertIn("Basketball basics", page)
        for text in ("Morning swim", "Strength training", "Deniz Aksoy"):
            self.assertNotIn(text, page)

    def test_members_and_trainers_cannot_open_any_admin_page(self):
        allowed = {"static", "auth.login", "auth.logout", "portal.index", "portal.password"}
        for username, password in (("deniz", MEMBER_PASSWORD), ("burak", TRAINER_PASSWORD)):
            self.log_in_as(username, password)
            for rule in self.app.url_map.iter_rules():
                if rule.endpoint in allowed:
                    continue
                url = re.sub(r"<[^>]+>", "1", rule.rule)
                for method in rule.methods & {"GET", "POST"}:
                    response = self.client.open(url, method=method)
                    if rule.endpoint == "dashboard.index":
                        self.assertEqual(response.location, "/my/")
                    else:
                        self.assertEqual(response.status_code, 403, f"{username} {method} {url}")
            self.post("/logout")
        self.assertEqual(len(self.rows("SELECT * FROM members")), 5)

    def test_passwords_are_hashed(self):
        for row in self.rows("SELECT password_hash FROM accounts"):
            self.assertTrue(row["password_hash"].startswith(("scrypt:", "pbkdf2:")))

    def test_username_must_be_free_and_password_long_enough(self):
        self.login()
        for username in ("DENIZ", test_plan.USERNAME.upper()):
            response = self.post("/members/2/login", username=username, password="long-enough")
            self.assertIn("already used", response.text)
        response = self.post("/members/2/login", username="elif", password="short")
        self.assertIn("at least 8 characters", response.text)
        self.assertEqual(len(self.rows("SELECT * FROM accounts")), 2)

    def test_admin_can_change_username_without_changing_password(self):
        self.login()
        self.post("/members/1/login", username="deniz2", password="")
        self.post("/logout")
        self.assertEqual(self.log_in_as("deniz2", MEMBER_PASSWORD).request.path, "/my/")

    def test_member_can_change_their_password(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        response = self.post("/my/password", current_password="wrong", password="brand-new-pass")
        self.assertIn("Current password is wrong.", response.text)
        self.post("/my/password", current_password=MEMBER_PASSWORD, password="brand-new-pass")
        self.post("/logout")
        self.assertIn("Wrong username", self.log_in_as("deniz", MEMBER_PASSWORD).text)
        self.assertEqual(self.log_in_as("deniz", "brand-new-pass").request.path, "/my/")

    def test_removed_login_or_member_is_logged_out(self):
        for url in ("/members/1/login/delete", "/members/1/delete"):
            other = self.app.test_client()
            other.post("/login", data={"username": "deniz", "password": MEMBER_PASSWORD})
            self.assertEqual(other.get("/my/").status_code, 200)
            self.login()
            self.post(url)
            self.assertEqual(other.get("/my/").location, "/login")
            self.post("/members/1/login", username="deniz", password=MEMBER_PASSWORD)
        self.assertEqual(len(self.rows("SELECT * FROM accounts")), 1)

    def test_older_database_gets_the_new_table(self):
        self.run_sql("DROP TABLE accounts")
        create_app({"SECRET_KEY": "test", "DATABASE": self.app.config["DATABASE"]})
        self.assertEqual(self.rows("SELECT * FROM accounts"), [])
        self.assertEqual(len(self.rows("SELECT * FROM members")), 5)


if __name__ == "__main__":
    unittest.main()
