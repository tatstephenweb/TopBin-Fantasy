"""Run with:  python -m unittest test_auth.py -v   (uses a throwaway in-memory database)"""
import unittest

from app import create_app
from models import User, db


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                               "WTF_CSRF_ENABLED": False})
        self.client = self.app.test_client()

    def register(self, **kw):
        data = {"username": "tat_01", "email": "Tat@Example.com", "password": "longenough1", "confirm": "longenough1"}
        data.update(kw)
        return self.client.post("/register", data=data)

    def test_register_logs_in_and_stores_hashed_password(self):
        r = self.register()
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            u = User.query.one()
            self.assertEqual(u.email, "tat@example.com")
            self.assertNotEqual(u.password_hash, "longenough1")
        self.assertEqual(self.client.get("/squad").status_code, 200)

    def test_bad_input_rejected(self):
        for bad in ({"username": "a"}, {"email": "nope"}, {"password": "short", "confirm": "short"},
                    {"confirm": "different123"}):
            self.assertEqual(self.register(**bad).status_code, 400, bad)
        with self.app.app_context():
            self.assertEqual(User.query.count(), 0)

    def test_duplicates_rejected_case_insensitively(self):
        self.register()
        self.client.post("/logout")
        self.assertEqual(self.register(username="TAT_01", email="other@example.com").status_code, 400)
        self.assertEqual(self.register(username="someone", email="tat@example.com").status_code, 400)

    def test_login_by_username_or_email_and_wrong_password(self):
        self.register()
        self.client.post("/logout")
        self.assertEqual(self.client.post("/login", data={"identifier": "tat_01", "password": "wrongpass"}).status_code, 401)
        self.assertEqual(self.client.post("/login", data={"identifier": "TAT_01", "password": "longenough1"}).status_code, 302)
        self.client.post("/logout")
        self.assertEqual(self.client.post("/login", data={"identifier": "tat@example.com", "password": "longenough1"}).status_code, 302)

    def test_squad_requires_login_and_next_is_safe(self):
        r = self.client.get("/squad")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login?next=%2Fsquad", r.headers["Location"])
        self.register()
        self.client.post("/logout")
        r = self.client.post("/login?next=https://evil.example", data={"identifier": "tat_01", "password": "longenough1"})
        self.assertNotIn("evil.example", r.headers["Location"])

    def test_pages_render_with_new_design_and_no_uefa_branding(self):
        for path in ("/", "/login", "/register"):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIn("Satoshi", html)
            self.assertNotIn("UEFA", html)
        self.register()
        html = self.client.get("/squad").get_data(as_text=True)
        for needle in ("pitchFormation", "playerTableBody", "autoFillBtn", "autoFillBtnMobile", "PLAYERS_DATA", "mobileMenuBtn"):
            self.assertIn(needle, html)
        self.assertEqual(html.count("getElementById('mobileMenuBtn')"), 1)  # toggled once, not twice
        self.assertNotIn("UEFA", html)

    def test_logout(self):
        self.register()
        self.assertEqual(self.client.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/squad").status_code, 302)


if __name__ == "__main__":
    unittest.main()
