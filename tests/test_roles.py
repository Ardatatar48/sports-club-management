"""Logins of members and trainers: what each role can and cannot open."""
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_plan  # noqa: E402
from sportsclub import create_app  # noqa: E402
from sportsclub.db import seed_demo  # noqa: E402

MEMBER_PASSWORD, TRAINER_PASSWORD = "member-pass", "trainer-pass"


class RoleTestCase(test_plan.AppTestCase):
    """Uses the demo records: member 1 is Deniz Aksoy, trainer 1 is Burak Sezer."""

    def setUp(self):
        super().setUp()
        # Never ask the real Qwen. Tests that need an answer use qwen_says().
        self.urlopen = mock.patch("urllib.request.urlopen", side_effect=OSError("off")).start()
        self.addCleanup(mock.patch.stopall)
        with self.app.app_context():
            seed_demo()
        self.login()
        self.post("/members/1/login", username="deniz", password=MEMBER_PASSWORD)
        self.post("/trainers/1/login", username="burak", password=TRAINER_PASSWORD)
        self.post("/logout")

    def qwen_says(self, *answers):
        self.urlopen.side_effect = [
            io.BytesIO(json.dumps({"message": {"content": answer}}).encode()) for answer in answers
        ]

    def run_command(self, name):
        with self.app.app_context():
            return self.app.test_cli_runner().invoke(args=[name])

    def log_in_as(self, username, password):
        return self.post("/login", username=username, password=password)


class RoleTests(RoleTestCase):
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
        allowed = {"static", "auth.login", "auth.logout"}
        for username, password in (("deniz", MEMBER_PASSWORD), ("burak", TRAINER_PASSWORD)):
            self.log_in_as(username, password)
            for rule in self.app.url_map.iter_rules():
                if rule.endpoint in allowed or rule.endpoint.startswith("portal."):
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
        self.run_sql("ALTER TABLE training_sessions DROP COLUMN member_id")
        self.run_sql("ALTER TABLE training_sessions DROP COLUMN advice")
        for column in ("sport", "lesson", "forwarded_by", "notice_open"):
            self.run_sql(f"ALTER TABLE training_requests DROP COLUMN {column}")
        create_app({"SECRET_KEY": "test", "DATABASE": self.app.config["DATABASE"]})
        self.assertEqual(self.rows("SELECT * FROM accounts"), [])
        self.assertEqual(self.rows("SELECT sport, lesson, forwarded_by FROM training_requests"), [])
        self.assertEqual(len(self.rows("SELECT id, member_id, advice FROM training_sessions")), 5)
        self.assertEqual(len(self.rows("SELECT * FROM members")), 5)

    def test_demo_logins_work_and_keep_the_records(self):
        result = self.run_command("demo-logins")
        self.assertEqual(result.exit_code, 0, result.output)
        for username, path in (("admin", "/"), ("deniz", "/my/"), ("burak", "/my/"),
                               ("naz", "/my/"), ("can", "/my/")):
            self.assertEqual(self.log_in_as(username, "admin").request.path, path, username)
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM members")[0]["n"], 5)
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM accounts")[0]["n"], 4)

    def test_first_start_creates_demo_logins_but_not_on_a_published_site(self):
        for published in (False, True):
            with tempfile.TemporaryDirectory() as folder:
                database = Path(folder) / "new.sqlite"
                app = create_app({"SECRET_KEY": "test", "DATABASE": str(database),
                                  "SESSION_COOKIE_SECURE": published})
                self.client = app.test_client()
                self.client.get("/static/style.css").close()
                self.assertEqual(database.exists(), not published)
                if not published:
                    for username, path in (("admin", "/"), ("deniz", "/my/"), ("burak", "/my/")):
                        self.assertEqual(self.log_in_as(username, "admin").request.path, path)

    def test_seed_demo_creates_logins_only_in_an_empty_database(self):
        self.assertNotEqual(self.run_command("seed-demo").exit_code, 0)
        self.assertIn("Wrong username", self.log_in_as("admin", "admin").text)
        for table in ("training_sessions", "memberships", "accounts", "members", "trainers",
                      "membership_plans"):
            self.run_sql(f"DELETE FROM {table}")
        self.assertEqual(self.run_command("seed-demo").exit_code, 0)
        self.assertEqual(self.log_in_as("admin", "admin").request.path, "/")


class PrivateTrainingTests(RoleTestCase):
    """Deniz (member 1) and Elif (member 2) with Burak (trainer 1) and Naz (trainer 2)."""

    def setUp(self):
        super().setUp()
        self.login()
        self.post("/members/2/login", username="elif", password=MEMBER_PASSWORD)
        self.post("/trainers/2/login", username="naz", password=TRAINER_PASSWORD)

    def training(self, person_id=1, start="10:00", end="11:00", offset=2, title="Shooting"):
        return {"person_id": person_id, "title": title, "session_date": test_plan.day(offset),
                "start_time": start, "end_time": end}

    def request_as_deniz(self, **changes):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        return self.post("/my/requests/new", **self.training(**changes))

    def test_only_the_chosen_member_sees_a_private_training(self):
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.assertIn("planned for Deniz Aksoy", self.post("/my/trainings/give", **self.training()).text)
        self.assertIn("Shooting", self.log_in_as("deniz", MEMBER_PASSWORD).text)
        self.assertNotIn("Shooting", self.log_in_as("elif", MEMBER_PASSWORD).text)
        self.assertNotIn("Shooting", self.log_in_as("naz", TRAINER_PASSWORD).text)
        self.login()
        self.assertIn("(private, Deniz Aksoy)", self.page("/schedule/"))

    def test_accepted_request_becomes_a_training(self):
        self.assertIn("Pending", self.request_as_deniz().text)
        self.assertIn("Training requests", self.log_in_as("burak", TRAINER_PASSWORD).text)
        self.post("/my/requests/1/accept")
        self.post("/my/requests/1/accept")
        private = self.rows("SELECT * FROM training_sessions WHERE member_id IS NOT NULL")
        self.assertEqual([(row["member_id"], row["trainer_id"]) for row in private], [(1, 1)])
        self.assertIn("Accepted", self.log_in_as("deniz", MEMBER_PASSWORD).text)

    def test_declined_request_adds_no_training(self):
        self.request_as_deniz()
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.post("/my/requests/1/decline")
        self.assertEqual(self.rows("SELECT * FROM training_sessions WHERE member_id IS NOT NULL"), [])
        self.assertIn("Declined", self.log_in_as("deniz", MEMBER_PASSWORD).text)

    def test_another_trainer_cannot_answer_or_cancel(self):
        self.request_as_deniz()
        self.log_in_as("naz", TRAINER_PASSWORD)
        self.assertIn("no longer open", self.post("/my/requests/1/accept").text)
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.post("/my/requests/1/accept")
        self.log_in_as("naz", TRAINER_PASSWORD)
        self.assertEqual(self.post("/my/trainings/6/cancel").status_code, 404)
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.assertEqual(self.post("/my/trainings/3/cancel").status_code, 404)  # a club session
        self.assertIn("is cancelled", self.post("/my/trainings/6/cancel").text)

    def test_busy_trainer_or_member_is_rejected(self):
        self.request_as_deniz(start="10:30", end="11:30")
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.post("/my/trainings/give", **self.training(person_id=2))
        self.assertIn("You already have Shooting", self.post("/my/trainings/give", **self.training()).text)
        self.assertIn("You already have Shooting", self.post("/my/requests/1/accept").text)
        self.assertEqual(self.rows("SELECT status FROM training_requests")[0]["status"], "Pending")
        self.log_in_as("naz", TRAINER_PASSWORD)
        response = self.post("/my/trainings/give", **self.training(person_id=2))
        self.assertIn("member already has a private training", response.text)

    def test_bad_input_is_rejected(self):
        self.assertIn("Choose a trainer", self.request_as_deniz(person_id=99).text)
        self.assertIn("in the past", self.request_as_deniz(offset=-1).text)
        self.assertIn("after the start time", self.request_as_deniz(end="09:00").text)
        self.assertIn("Title is required", self.request_as_deniz(title=" ").text)
        self.assertEqual(self.rows("SELECT * FROM training_requests"), [])

    def test_each_role_has_only_its_own_actions(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        for url in ("/my/trainings/give", "/my/trainings/1/cancel", "/my/requests/1/accept",
                    "/my/trainings/1/advice", "/my/trainings/1/tip",
                    "/my/requests/1/forward"):
            self.assertEqual(self.client.post(url).status_code, 403, url)
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.assertEqual(self.client.get("/my/requests/new").status_code, 403)
        self.assertEqual(self.client.post("/my/requests/1/notice/close").status_code, 403)

    def give_deniz_a_training(self):
        self.log_in_as("burak", TRAINER_PASSWORD)
        return self.post("/my/trainings/give", **self.training())

    def test_accepting_opens_the_advice_page_and_the_member_reads_it(self):
        self.request_as_deniz()
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.assertEqual(self.post("/my/requests/1/accept").request.path, "/my/trainings/6/advice")
        self.post("/my/trainings/6/advice", advice="Watch the <b>jump shot</b>.")
        page = self.log_in_as("deniz", MEMBER_PASSWORD).text
        self.assertIn("Watch the &lt;b&gt;jump shot&lt;/b&gt;.", page)
        self.assertNotIn("jump shot", self.log_in_as("elif", MEMBER_PASSWORD).text)

    def test_advice_can_be_removed_but_not_be_too_long(self):
        self.give_deniz_a_training()
        self.assertIn("at most 500", self.post("/my/trainings/6/advice", advice="x" * 501).text)
        self.post("/my/trainings/6/advice", advice="Bring water")
        self.post("/my/trainings/6/advice", advice=" ")
        self.assertEqual(self.rows("SELECT advice FROM training_sessions WHERE id = 6")[0]["advice"], "")

    def test_only_the_own_trainer_can_advise(self):
        self.give_deniz_a_training()
        self.log_in_as("naz", TRAINER_PASSWORD)
        for url in ("/my/trainings/6/advice", "/my/trainings/6/tip"):
            self.assertEqual(self.client.post(url).status_code, 404, url)

    def test_ai_tip_asks_qwen_without_the_members_name_and_saves_nothing(self):
        self.give_deniz_a_training()
        self.qwen_says(" Watch the set shot.\n")
        response = self.client.post("/my/trainings/6/tip")
        self.assertEqual(response.json, {"tip": "Watch the set shot."})
        sent = self.urlopen.call_args.args[0].data.decode()
        self.assertIn("qwen2.5", sent)
        self.assertIn("Shooting", sent)
        self.assertNotIn("Deniz", sent)
        self.assertEqual(self.rows("SELECT advice FROM training_sessions WHERE id = 6")[0]["advice"], "")

    def test_ai_tip_gives_a_clear_message_when_qwen_is_off(self):
        self.give_deniz_a_training()
        for problem in ({"side_effect": OSError("off")}, {"return_value": io.BytesIO(b"not json")}):
            with mock.patch("urllib.request.urlopen", **problem):
                response = self.client.post("/my/trainings/6/tip")
            self.assertEqual(response.status_code, 503)
            self.assertIn("write the advice yourself", response.json["error"])

    def test_member_is_told_who_teaches_the_requested_sport(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        self.qwen_says('{"sport": "swimming"}')
        wanted = self.training(title="yüzme dersi")  # sent to Burak, who teaches basketball
        page = self.post("/my/requests/new", **wanted).text
        self.assertIn("You can take this training from Naz Erden.", page)
        self.assertEqual(self.rows("SELECT * FROM training_requests"), [])
        self.post("/my/requests/new", **wanted, send_to=2)
        saved = self.rows("SELECT trainer_id, lesson FROM training_requests")
        self.assertEqual(saved, [{"trainer_id": 2, "lesson": "Swimming"}])

    def test_member_is_told_when_no_trainer_teaches_it_but_can_still_send(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        self.qwen_says('{"sport": "archery"}', '{"lesson": "None of these"}')
        wanted = self.training(title="okçuluk eğitimi")
        page = self.post("/my/requests/new", **wanted).text
        self.assertIn("This looks like archery", page)
        self.assertIn("No trainer at the club teaches it, so Burak Sezer may not be able", page)
        self.post("/my/requests/new", **wanted, send_to=1)
        self.assertIn("No trainer at the club teaches it", self.log_in_as("burak", TRAINER_PASSWORD).text)

    def test_changed_title_is_checked_again(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        self.qwen_says('{"sport": "swimming"}', '{"sport": "archery"}', '{"lesson": "None of these"}')
        self.post("/my/requests/new", **self.training(title="yüzme"))
        page = self.post("/my/requests/new", **self.training(title="okçuluk"), send_to=2).text
        self.assertIn("Naz Erden may not be able", page)
        self.assertEqual(self.rows("SELECT * FROM training_requests"), [])

    def test_fitting_request_or_silent_qwen_sends_at_once(self):
        self.log_in_as("deniz", MEMBER_PASSWORD)
        self.post("/my/requests/new", **self.training(title="Shooting"))
        self.qwen_says('{"sport": "basketball"}')
        self.post("/my/requests/new", **self.training(title="Free throws"))
        saved = self.rows("SELECT sport FROM training_requests ORDER BY id")
        self.assertEqual([row["sport"] for row in saved], [None, "basketball"])

    def test_trainer_forwards_a_request_to_the_right_trainer(self):
        self.request_as_deniz(title="yüzme dersi")
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.qwen_says('{"sport": "swimming"}')
        page = self.page("/my/requests/1/forward")
        self.assertIn("Naz Erden can give it.", page)
        self.assertIn('<option value="2" selected>', page)
        self.assertIn("Choose a trainer", self.post("/my/requests/1/forward", trainer_id=1).text)
        self.assertIn("forwarded to Naz Erden", self.post("/my/requests/1/forward", trainer_id=2).text)
        self.assertIn("no longer open", self.post("/my/requests/1/accept").text)
        self.assertIn("forwarded by Burak Sezer", self.log_in_as("deniz", MEMBER_PASSWORD).text)
        self.log_in_as("naz", TRAINER_PASSWORD)
        self.assertEqual(self.post("/my/requests/1/accept").request.path, "/my/trainings/6/advice")

    def test_member_is_notified_of_a_forwarded_request_until_they_close_it(self):
        notice = "Burak Sezer recommends Naz Erden (Swimming)"
        self.assertNotIn("recommends", self.request_as_deniz(title="yüzme dersi").text)
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.post("/my/requests/1/forward", trainer_id=2)
        self.log_in_as("elif", MEMBER_PASSWORD)
        self.assertNotIn("recommends", self.post("/my/requests/1/notice/close").text)
        self.assertIn(notice, self.log_in_as("deniz", MEMBER_PASSWORD).text)
        self.assertIn(notice, self.page("/my/"))
        page = self.post("/my/requests/1/notice/close").text
        self.assertNotIn(notice, page)
        self.assertIn("(forwarded by Burak Sezer)", page)

    def test_deleting_the_member_removes_their_private_trainings(self):
        self.log_in_as("burak", TRAINER_PASSWORD)
        self.post("/my/trainings/give", **self.training())
        self.login()
        self.post("/members/1/delete")
        self.assertNotIn("Shooting", self.page("/schedule/"))


if __name__ == "__main__":
    unittest.main()
