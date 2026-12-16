from flask import Flask, render_template
from flask_login import LoginManager, login_required
from flask_wtf import CSRFProtect

from config import DATABASE_URL, SECRET_KEY
from models import User, db

login_manager = LoginManager()
csrf = CSRFProtect()


def create_app(overrides=None):
    app = Flask(__name__)
    url = DATABASE_URL
    if url.startswith("postgres://"):  # Render/Heroku style URL
        url = url.replace("postgres://", "postgresql://", 1)
    app.config.update(SQLALCHEMY_DATABASE_URI=url, SECRET_KEY=SECRET_KEY)
    if overrides:  # used by the tests
        app.config.update(overrides)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to see that page."
    login_manager.login_message_category = "info"

    from auth import bp as auth_bp
    app.register_blueprint(auth_bp)

    @app.route("/")
    def home():
        return render_template("home.html")

    @app.route("/squad")
    @login_required
    def squad():
        return render_template("squad.html")  # placeholder until the squad picker is built

    with app.app_context():
        db.create_all()
    return app


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


if __name__ == "__main__":
    create_app().run(debug=True)
