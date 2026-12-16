from flask import Flask, render_template
from flask_login import LoginManager, login_required
from flask_wtf import CSRFProtect

from config import DATABASE_URL, SECRET_KEY
from models import User, db

login_manager = LoginManager()
csrf = CSRFProtect()


def _normalize_database_url(raw_url: str) -> str:
    if raw_url and raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql://", 1)
    return raw_url


def create_app(overrides: dict | None = None) -> Flask:
    flask_app = Flask(__name__)
    db_url = _normalize_database_url(DATABASE_URL)

    flask_app.config.update(
        SQLALCHEMY_DATABASE_URI=db_url,
        SECRET_KEY=SECRET_KEY,
    )
    if overrides:
        flask_app.config.update(overrides)

    db.init_app(flask_app)
    csrf.init_app(flask_app)
    login_manager.init_app(flask_app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to see that page."
    login_manager.login_message_category = "info"

    from auth import bp as auth_bp
    flask_app.register_blueprint(auth_bp)

    @flask_app.route("/")
    def home():
        return render_template("home.html")

    @flask_app.route("/squad")
    @login_required
    def squad():
        return render_template("squad.html")

    with flask_app.app_context():
        db.create_all()

    return flask_app


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
