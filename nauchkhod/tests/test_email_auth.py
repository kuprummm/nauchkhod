"""Проверки регистрации и восстановления; SMTP имитируется, письма не отправляются."""
import importlib
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with tempfile.TemporaryDirectory() as bootstrap:
    with patch.dict(os.environ, {"DB_PATH": str(Path(bootstrap) / "bootstrap.db"),
                                "SECRET_KEY": "test-only-secret", "SEED_DEMO_DATA": "0"}):
        server = importlib.import_module("app")
notify = importlib.import_module("notify")


class EmailAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(setattr, server, "DB_PATH", server.DB_PATH)
        server.DB_PATH = str(Path(self.temp.name) / "test.db")
        env = patch.dict(os.environ, {"SMTP_HOST": "smtp.mail.ru", "SMTP_PORT": "465",
                                     "SMTP_USER": "sender@mail.ru", "SMTP_PASSWORD": "test-app-password",
                                     "SMTP_FROM": "", "SEED_DEMO_DATA": "0"})
        env.start(); self.addCleanup(env.stop)
        clock = patch.object(server.time, "time", return_value=1700000000)
        self.clock = clock.start(); self.addCleanup(clock.stop)
        sleep = patch.object(server.time, "sleep")
        sleep.start(); self.addCleanup(sleep.stop)
        random = patch.object(server.secrets, "randbelow", return_value=123456)
        self.random = random.start(); self.addCleanup(random.stop)
        smtp = patch.object(notify.smtplib, "SMTP_SSL")
        self.factory = smtp.start(); self.addCleanup(smtp.stop)
        self.smtp = self.factory.return_value.__enter__.return_value
        server.app.config.update(TESTING=True)
        with server.app.app_context():
            server.init_db()
        self.client = server.app.test_client()

    def post(self, path, payload=None, status=200, client=None):
        response = (client or self.client).post(path, json=payload or {})
        self.assertEqual(response.status_code, status, response.get_json())
        data = response.get_json()
        self.assertNotIn("dev_code", data)
        self.assertNotRegex(response.get_data(as_text=True), r':\s*"123456"')
        return data

    def start(self, email="person@example.test", client=None):
        return self.post("/api/register", {"name": "Тестовый Пользователь", "role": "student",
                                         "contact": email, "agree": True}, client=client)

    def db(self, sql, args=()):
        with server.app.app_context():
            cur = server.get_db().execute(sql, args)
            result = [dict(row) for row in cur.fetchall()]
            server.get_db().commit()
            return result

    def finish(self, email="person@example.test"):
        self.start(email)
        self.post("/api/verify", {"code": "123456"})
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"})

    def test_registration_sends_email_and_stores_only_hash(self):
        self.start(" Person@Example.Test ")
        self.smtp.login.assert_called_once_with("sender@mail.ru", "test-app-password")
        message = self.smtp.send_message.call_args.args[0]
        self.assertEqual(message["From"], "sender@mail.ru")
        self.assertEqual(message["To"], "person@example.test")
        self.assertIn("регистрации", message["Subject"])
        self.assertIn("123456", message.get_content())
        row = self.db("SELECT * FROM verifications")[0]
        self.assertEqual(row["contact_type"], "email")
        self.assertEqual(row["code_hash"], server.hash_code("123456"))
        self.assertNotEqual(row["code_hash"], "123456")
        self.assertEqual(row["expires_at"] - row["last_sent_at"], 600)
        status = self.client.get("/api/verify").get_json()
        self.assertEqual(status["contact_type"], "email")
        self.assertNotIn("123456", str(status))

    def test_account_created_only_after_confirmation(self):
        self.start()
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"}, 403)
        self.assertEqual(self.db("SELECT * FROM users"), [])
        self.post("/api/verify", {"code": "123456"})
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"})
        user = self.db("SELECT * FROM users")[0]
        self.assertEqual(user["email"], "person@example.test")
        self.assertIsNone(user["phone"])
        self.assertTrue(server.check_password_hash(user["password_hash"], "Password123"))
        self.post("/api/login", {"contact": "person@example.test", "password": "Password123"})
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"}, 403)

    def test_phone_registration_and_reset_rejected(self):
        for phone in ("+7 900 123-45-67", "89001234567", "9001234567"):
            self.post("/api/register", {"name": "Тестовый Пользователь", "role": "school",
                                      "contact": phone, "agree": True}, 400)
            self.post("/api/reset", {"contact": phone}, 400)
        self.smtp.send_message.assert_not_called()
        self.assertEqual(self.db("SELECT * FROM verifications"), [])

    def test_invalid_email_rejected(self):
        for email in ("", "no-at-sign", "person@", "person@host", "person name@test.ru"):
            self.post("/api/register", {"name": "Тестовый Пользователь", "role": "school",
                                      "contact": email, "agree": True}, 400)
        self.smtp.send_message.assert_not_called()

    def test_missing_smtp_has_no_fallback_or_code_in_logs(self):
        with patch.dict(os.environ, {"SMTP_PASSWORD": ""}), patch("builtins.print") as output:
            result = self.post("/api/register", {"name": "Тест", "role": "student",
                                               "contact": "person@example.test", "agree": True}, 503)
            self.assertIn("не настроена", result["error"])
            output.assert_not_called()
        self.smtp.send_message.assert_not_called()
        self.assertEqual(self.client.get("/api/verify").status_code, 404)

    def test_smtp_failure_invalidates_code(self):
        self.smtp.send_message.side_effect = notify.smtplib.SMTPException("simulated failure")
        with self.assertLogs(server.app.logger, level="WARNING") as logs:
            self.post("/api/register", {"name": "Тест", "role": "student",
                                       "contact": "person@example.test", "agree": True}, 502)
        self.assertNotIn("123456", str(logs.output))
        self.assertNotIn("test-app-password", str(logs.output))
        row = self.db("SELECT * FROM verifications")[0]
        self.assertEqual(row["code_hash"], "")
        self.assertEqual(row["expires_at"], 0)
        self.assertEqual(row["used"], 1)
        self.post("/api/verify", {"code": "123456"}, 404)

    def test_five_attempts_and_resend_replaces_code(self):
        self.start()
        for _ in range(5):
            self.post("/api/verify", {"code": "999999"}, 400)
        self.post("/api/verify", {"code": "123456"}, 429)
        self.post("/api/verify/resend", {}, 429)
        self.clock.return_value += 61
        self.random.return_value = 654321
        self.post("/api/verify/resend")
        self.assertEqual(self.db("SELECT attempts FROM verifications")[0]["attempts"], 0)
        self.post("/api/verify", {"code": "123456"}, 400)
        self.post("/api/verify", {"code": "654321"})

    def test_expiration_and_expired_confirmation_can_be_resent(self):
        self.start()
        self.post("/api/verify", {"code": "123456"})
        self.clock.return_value += 601
        self.assertFalse(self.client.get("/api/verify").get_json()["verified"])
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"}, 403)
        self.post("/api/verify", {"code": "123456"}, 400)
        self.post("/api/verify/resend")
        self.assertFalse(self.client.get("/api/verify").get_json()["verified"])
        self.post("/api/verify", {"code": "123456"})

    def test_email_limits_across_sessions_and_purposes(self):
        self.finish()
        other = server.app.test_client()
        self.post("/api/reset", {"contact": "person@example.test"}, 429, client=other)
        self.clock.return_value += 61
        self.post("/api/reset", {"contact": "person@example.test"}, client=other)
        self.assertEqual(self.smtp.send_message.call_count, 2)

    def test_hourly_send_limit(self):
        self.start()
        for _ in range(9):
            self.clock.return_value += 61
            self.post("/api/verify/resend")
        self.clock.return_value += 61
        self.post("/api/verify/resend", {}, 429)
        self.assertEqual(self.smtp.send_message.call_count, 10)
        self.clock.return_value += 3601
        self.post("/api/verify/resend")

    def test_reset_changes_password_and_consumes_verifications(self):
        self.finish()
        self.clock.return_value += 61
        self.post("/api/reset", {"contact": "person@example.test"})
        message = self.smtp.send_message.call_args.args[0]
        self.assertIn("Восстановление", message["Subject"])
        self.post("/api/verify", {"code": "123456"})
        self.post("/api/set-password", {"password": "NewPassword123", "password2": "NewPassword123"})
        self.post("/api/login", {"contact": "person@example.test", "password": "Password123"}, 401)
        self.post("/api/login", {"contact": "person@example.test", "password": "NewPassword123"})
        self.assertTrue(all(row["used"] for row in self.db("SELECT used FROM verifications")))

    def test_other_session_cannot_verify_or_set_password(self):
        self.start()
        other = server.app.test_client()
        self.post("/api/verify", {"code": "123456"}, 404, client=other)
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"}, 403, client=other)

    def test_failed_resend_does_not_leave_working_code(self):
        self.start()
        self.clock.return_value += 61
        self.smtp.send_message.side_effect = OSError("simulated failure")
        with self.assertLogs(server.app.logger, level="WARNING"):
            self.post("/api/verify/resend", {}, 502)
        self.post("/api/verify", {"code": "123456"}, 400)

    def test_legacy_phone_confirmation_is_disabled_but_account_login_works(self):
        self.db("INSERT INTO users(name,phone,password_hash,role) VALUES (?,?,?,'student')",
                ("Старый Пользователь", "+79001234567", server.generate_password_hash("Password123")))
        self.post("/api/login", {"contact": "+79001234567", "password": "Password123"})
        self.db("INSERT INTO verifications(purpose,contact,contact_type,name,role,code_hash,expires_at,last_sent_at,verified) VALUES ('register',?,'phone','Тест','student',?,?,?,1)",
                ("+79007654321", server.hash_code("123456"), self.clock.return_value + 600, self.clock.return_value))
        vid = self.db("SELECT MAX(id) AS id FROM verifications")[0]["id"]
        with self.client.session_transaction() as session:
            session["verif_id"] = vid
        self.post("/api/verify", {"code": "123456"}, 404)
        self.post("/api/set-password", {"password": "Password123", "password2": "Password123"}, 403)

    def test_duplicate_registration_and_missing_reset(self):
        self.finish()
        self.post("/api/register", {"name": "Тест", "role": "student",
                                   "contact": "person@example.test", "agree": True}, 409)
        self.post("/api/reset", {"contact": "missing@example.test"}, 404)

    def test_smtp_starttls_alternative(self):
        with patch.dict(os.environ, {"SMTP_PORT": "587"}), patch.object(notify.smtplib, "SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            notify.send("email", "person@example.test", "Проверка SMTP", subject="Тест")
            smtp.starttls.assert_called_once()
            self.assertEqual(smtp.ehlo.call_count, 2)
            smtp.login.assert_called_once_with("sender@mail.ru", "test-app-password")
            smtp.send_message.assert_called_once()

    def test_pages_and_existing_catalog_endpoints(self):
        for page in ROOT.joinpath("public").glob("*.html"):
            with self.client.get("/" + page.name) as response:
                self.assertEqual(response.status_code, 200, page.name)
        for path in ("/api/me", "/api/stats", "/api/labs", "/api/mentors", "/api/projects"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        for name in ("register", "reset"):
            html = ROOT.joinpath("public", name + ".html").read_text()
            self.assertIn('type="email"', html)
            self.assertNotIn("номер телефона", html)
        scripts = "".join(ROOT.joinpath("public/js", name + ".js").read_text()
                          for name in ("register", "reset", "verify"))
        self.assertNotIn("dev_code", scripts)
        self.assertNotIn("SMS", scripts)

    def test_concurrent_requests_cannot_bypass_attempt_limit(self):
        self.start()
        with self.client.session_transaction() as session:
            vid = session["verif_id"]
        def attempt(_):
            client = server.app.test_client()
            with client.session_transaction() as session:
                session["verif_id"] = vid
            return client.post("/api/verify", json={"code": "999999"}).status_code
        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(attempt, range(12)))
        self.assertEqual(statuses.count(400), 5)
        self.assertEqual(statuses.count(429), 7)
        self.assertEqual(self.db("SELECT attempts FROM verifications")[0]["attempts"], 5)

    def test_confirmation_can_only_create_one_account_concurrently(self):
        self.start()
        self.post("/api/verify", {"code": "123456"})
        with self.client.session_transaction() as session:
            vid = session["verif_id"]
        def save(_):
            client = server.app.test_client()
            with client.session_transaction() as session:
                session["verif_id"] = vid
            return client.post("/api/set-password", json={"password": "Password123", "password2": "Password123"}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(save, range(2)))
        self.assertEqual(sorted(statuses), [200, 403])
        self.assertEqual(len(self.db("SELECT * FROM users")), 1)

    def test_schema_upgrade_keeps_existing_data(self):
        self.finish()
        self.db("DROP TABLE email_deliveries")
        with server.app.app_context():
            server.init_db()
            self.assertEqual(server.query("SELECT COUNT(*) FROM email_deliveries", one=True)[0], 0)
            self.assertEqual(server.query("SELECT COUNT(*) FROM users", one=True)[0], 1)
            self.assertEqual(server.query("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.db("SELECT COUNT(*) AS n FROM labs")[0]["n"], 0)


if __name__ == "__main__":
    unittest.main()
