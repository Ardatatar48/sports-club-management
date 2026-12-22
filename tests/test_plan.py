"""The 14 test cases from Section 8 of the implementation plan, plus rule checks.

Run from the project folder with:  python -m unittest discover tests
"""
import re
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sportsclub import create_app  # noqa: E402
from sportsclub.db import get_db, init_db, seed_demo, set_admin  # noqa: E402
from sportsclub.memberships.rules import membership_status, renewed_end_date  # noqa: E402

USERNAME, PASSWORD = "test-admin", "only-for-tests"
TODAY = date.today()
MEMBER = {"full_name": "Test Member", "email": "member@example.com", "phone": "0533 111 22 33"}
TRAINER = {
    "full_name": "Test Trainer", "specialty": "Tennis",
    "email": "trainer@example.com", "phone": "0533 444 55 66",
}


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


class AppTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = create_app({
            "TESTING": True, "SECRET_KEY": "test",
            "DATABASE": str(Path(folder.name) / "test.sqlite"),
        })
        with self.app.app_context():
            init_db()
            set_admin(USERNAME, PASSWORD)
        self.client = self.app.test_client()

    def login(self, password=PASSWORD):
        return self.post("/login", username=USERNAME, password=password)

    def post(self, url, **data):
        return self.client.post(url, data=data, follow_redirects=True)

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.get_data(as_text=True)

    def rows(self, sql, *parameters):
        with self.app.app_context():
            return [dict(row) for row in get_db().execute(sql, parameters)]

    def run_sql(self, sql, *parameters):
        with self.app.app_context():
            get_db().execute(sql, parameters)
            get_db().commit()

    def total(self, key):
        found = re.search(rf'id="total-{key}"><dt>.*?</dt><dd>(\d+)</dd>', self.page("/"))
        return int(found.group(1))

    def add_plan(self, period="Monthly"):
        return self.post("/memberships/plans/create", name=period, period=period, price="100")

    def add_session(self, title="Evening tennis", start="18:00", end="19:00"):
        return self.post(
            "/schedule/create", title=title, session_date=day(1), start_time=start, end_time=end
        )


class PlanTestCases(AppTestCase):
    """One test for each case in the plan, in the same order."""

    def test_01_login_with_correct_password_opens_dashboard(self):
        response = self.login()
        self.assertEqual(response.request.path, "/")
        self.assertIn("Dashboard", response.text)

    def test_02_login_with_wrong_password_shows_error(self):
        response = self.login("wrong-password")
        self.assertEqual(response.request.path, "/login")
        self.assertIn("Wrong username or password.", response.text)

    def test_03_dashboard_without_login_redirects_to_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")

    def test_04_password_is_stored_hashed(self):
        stored = self.rows("SELECT password_hash FROM users")[0]["password_hash"]
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(stored.startswith(("scrypt:", "pbkdf2:")))

    def test_05_valid_member_appears_in_list(self):
        self.login()
        self.post("/members/add", **MEMBER)
        self.assertIn("Test Member", self.page("/members/"))

    def test_06_member_with_empty_name_is_not_saved(self):
        self.login()
        response = self.post("/members/add", **{**MEMBER, "full_name": "   "})
        self.assertIn("Full name is required.", response.text)
        self.assertEqual(self.rows("SELECT * FROM members"), [])

    def test_07_updated_and_deleted_member_changes_in_list(self):
        self.login()
        self.post("/members/add", **MEMBER)
        self.post("/members/1/edit", **{**MEMBER, "full_name": "New Name"})
        self.assertIn("New Name", self.page("/members/"))
        self.assertNotIn("Test Member", self.page("/members/"))
        self.post("/members/1/delete")
        self.assertNotIn("New Name", self.page("/members/"))

    def test_08_added_and_updated_trainer_is_listed_with_new_data(self):
        self.login()
        self.post("/trainers/add", **TRAINER)
        self.assertIn("Tennis", self.page("/trainers/"))
        self.post("/trainers/1/edit", **{**TRAINER, "specialty": "Volleyball"})
        self.assertIn("Volleyball", self.page("/trainers/"))
        self.assertNotIn("Tennis", self.page("/trainers/"))

    def test_09_assigned_trainer_is_shown_in_schedule(self):
        self.login()
        self.post("/trainers/add", **TRAINER)
        self.add_session()
        self.assertNotIn("Test Trainer", self.page("/schedule/"))
        self.post("/schedule/1/assign", trainer_id="1")
        self.assertIn("Test Trainer", self.page("/schedule/"))

    def test_10_cancelled_session_has_status_cancelled(self):
        self.login()
        self.add_session()
        self.post("/schedule/1/cancel")
        self.assertIn('status-cancelled">Cancelled<', self.page("/schedule/"))

    def test_11_monthly_renewal_moves_end_date_30_days(self):
        self.login()
        self.add_plan()
        self.post("/members/add", **MEMBER)
        self.post("/memberships/give", member_id="1", plan_id="1", start_date=day(-10))
        self.assertEqual(self.rows("SELECT end_date FROM memberships")[0]["end_date"], day(20))
        self.post("/memberships/1/renew", plan_id="1")
        self.assertEqual(self.rows("SELECT end_date FROM memberships")[0]["end_date"], day(50))

    def test_12_membership_with_past_end_date_is_expired(self):
        self.login()
        self.add_plan()
        self.post("/members/add", **MEMBER)
        self.post("/memberships/give", member_id="1", plan_id="1", start_date=day(-31))
        self.assertIn('status-expired">Expired<', self.page("/memberships/"))

    def test_13_dashboard_shows_correct_numbers(self):
        with self.app.app_context():
            seed_demo()
        self.login()
        expected = {"members": 5, "active": 3, "expired": 1, "trainers": 3, "upcoming": 3}
        self.assertEqual({key: self.total(key) for key in expected}, expected)
        page = self.page("/")
        self.assertIn('<td>3-Month</td><td class="number">1</td><td class="number">1</td>', page)
        self.assertIn('<td>Naz Erden</td><td class="number">1</td><td class="number">1</td>', page)

    def test_14_full_flow_is_shown_on_dashboard(self):
        self.login()
        self.add_plan()
        self.post("/members/add", **MEMBER)
        self.post("/memberships/give", member_id="1", plan_id="1", start_date=day(0))
        self.post("/trainers/add", **TRAINER)
        self.add_session()
        self.post("/schedule/1/assign", trainer_id="1")
        page = self.page("/")
        for text in ("Test Member", "Test Trainer", "Evening tennis", 'status-active">Active<'):
            self.assertIn(text, page)
        for key in ("members", "active", "trainers", "upcoming"):
            self.assertEqual(self.total(key), 1, key)


class RuleTests(AppTestCase):
    """Rules that the plan names as risks: dates, login on every page, bad input."""

    def test_renewal_periods(self):
        today = date(2026, 12, 22)
        for days, expected in ((30, "2027-01-31"), (90, "2027-04-01"), (365, "2028-01-01")):
            self.assertEqual(renewed_end_date("2027-01-01", days, today), expected)

    def test_expired_membership_is_renewed_from_today(self):
        self.assertEqual(renewed_end_date("2026-01-01", 30, date(2026, 12, 1)), "2026-12-31")

    def test_membership_is_active_on_its_last_day(self):
        today = date(2026, 12, 22)
        self.assertEqual(membership_status("2026-12-22", today), "Active")
        self.assertEqual(membership_status("2026-12-21", today), "Expired")

    def test_every_page_needs_login(self):
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint in ("static", "auth.login"):
                continue
            url = re.sub(r"<[^>]+>", "1", rule.rule)
            method = "GET" if "GET" in rule.methods else "POST"
            response = self.client.open(url, method=method)
            self.assertEqual((response.status_code, response.location), (302, "/login"), url)

    def test_logout_closes_the_session(self):
        self.login()
        self.post("/logout")
        self.assertEqual(self.client.get("/members/").status_code, 302)

    def test_sql_and_html_in_a_name_are_only_text(self):
        self.login()
        name = "x'); DROP TABLE members;-- <script>"
        self.post("/members/add", **{**MEMBER, "full_name": name})
        self.assertEqual(self.rows("SELECT full_name FROM members")[0]["full_name"], name)
        self.assertNotIn("-- <script>", self.page("/members/"))

    def test_duplicate_email_is_rejected(self):
        self.login()
        self.post("/members/add", **MEMBER)
        response = self.post("/members/add", **{**MEMBER, "email": "MEMBER@example.com"})
        self.assertIn("already uses this email", response.text)
        self.post("/trainers/add", **TRAINER)
        response = self.post("/trainers/add", **TRAINER)
        self.assertIn("already uses this email", response.text)

    def test_bad_input_is_rejected(self):
        self.login()
        cases = [
            ("/members/add", {**MEMBER, "email": "no-at-sign"}, "Enter an email"),
            ("/members/add", {**MEMBER, "phone": "abc"}, "Enter a phone"),
            ("/members/add", {**MEMBER, "birth_date": day(1)}, "cannot be in the future"),
            ("/memberships/plans/create", {"name": "P", "period": "Weekly", "price": "1"}, "Choose Monthly"),
            ("/memberships/plans/create", {"name": "P", "period": "Monthly", "price": "nan"}, "Enter a price"),
            ("/memberships/give", {}, "Choose a member"),
        ]
        self.add_plan()
        for url, data, message in cases:
            with self.subTest(url=url, data=data):
                self.assertIn(message, self.post(url, **data).text)
        self.assertIn("after the start time", self.add_session(start="19:00", end="18:00").text)
        response = self.post(
            "/schedule/create", title="Old", session_date=day(-1), start_time="10:00", end_time="11:00"
        )
        self.assertIn("cannot start in the past", response.text)

    def test_member_cannot_get_a_second_membership(self):
        self.login()
        self.add_plan()
        self.post("/members/add", **MEMBER)
        for _ in range(2):
            response = self.post("/memberships/give", member_id="1", plan_id="1", start_date=day(0))
        self.assertIn("Renew it instead", response.text)

    def test_deleting_a_member_removes_the_membership(self):
        self.login()
        self.add_plan()
        self.post("/members/add", **MEMBER)
        self.post("/memberships/give", member_id="1", plan_id="1", start_date=day(0))
        self.post("/members/1/delete")
        self.assertEqual(self.rows("SELECT * FROM memberships"), [])

    def test_trainer_cannot_have_two_sessions_at_once(self):
        self.login()
        self.post("/trainers/add", **TRAINER)
        self.add_session("First", "18:00", "19:00")
        self.add_session("Overlap", "18:30", "19:30")
        self.add_session("Next", "19:00", "20:00")
        self.post("/schedule/1/assign", trainer_id="1")
        self.assertIn("already has First", self.post("/schedule/2/assign", trainer_id="1").text)
        self.assertIn("is assigned to Next", self.post("/schedule/3/assign", trainer_id="1").text)

    def test_past_or_cancelled_session_cannot_be_changed(self):
        self.login()
        self.add_session()
        self.post("/schedule/1/cancel")
        self.assertIn("already cancelled", self.post("/schedule/1/assign", trainer_id="1").text)
        self.run_sql("UPDATE training_sessions SET status = 'Scheduled', session_date = ?", day(-1))
        self.assertIn("already over", self.post("/schedule/1/cancel").text)

    def test_missing_records_give_404(self):
        self.login()
        for url in ("/members/9", "/members/9/edit", "/trainers/9/edit", "/schedule/9/assign",
                    "/memberships/9/renew", "/nothing"):
            self.assertEqual(self.client.get(url).status_code, 404, url)


if __name__ == "__main__":
    unittest.main()
