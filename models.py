from datetime import datetime, timezone

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


# ---------- Real-world football data (filled by seed.py / the sync jobs) ----------

class Competition(db.Model):
    """A real league, e.g. Premier League. api_id is the provider's league id."""
    id = db.Column(db.Integer, primary_key=True)
    api_id = db.Column(db.Integer, unique=True, nullable=False)
    name = db.Column(db.String(80), nullable=False)
    season = db.Column(db.Integer, nullable=False)  # start year, e.g. 2026 for 2026/27
    season_api_id = db.Column(db.Integer)  # the provider's own id for that season
    teams = db.relationship("Team", backref="competition")


class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    api_id = db.Column(db.Integer, unique=True, nullable=False)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    code = db.Column(db.String(10))
    logo = db.Column(db.String(255))
    players = db.relationship("Player", backref="team")


class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    api_id = db.Column(db.Integer, unique=True, nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey("team.id"), index=True)
    name = db.Column(db.String(100), nullable=False)
    position = db.Column(db.String(3), nullable=False)  # GK / DEF / MID / FWD
    number = db.Column(db.Integer)
    photo = db.Column(db.String(255))
    price = db.Column(db.Float, nullable=False, default=5.0)  # fantasy price, set by us
    active = db.Column(db.Boolean, default=True)


class Gameweek(db.Model):
    """One calendar week (Mon-Sun) across all five leagues."""
    id = db.Column(db.Integer, primary_key=True)
    season = db.Column(db.Integer, nullable=False)
    number = db.Column(db.Integer, nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    deadline = db.Column(db.DateTime)  # first kickoff of the week (UTC)
    finished = db.Column(db.Boolean, default=False)
    __table_args__ = (db.UniqueConstraint("season", "start_date"),)


class Fixture(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    api_id = db.Column(db.Integer, unique=True, nullable=False)
    competition_id = db.Column(db.Integer, db.ForeignKey("competition.id"), nullable=False)
    gameweek_id = db.Column(db.Integer, db.ForeignKey("gameweek.id"), index=True)
    home_team_id = db.Column(db.Integer, db.ForeignKey("team.id"), nullable=False)
    away_team_id = db.Column(db.Integer, db.ForeignKey("team.id"), nullable=False)
    kickoff = db.Column(db.DateTime, nullable=False)  # UTC
    status = db.Column(db.String(10), default="NS")  # NS, 1H, HT, FT, PST ...
    home_goals = db.Column(db.Integer)
    away_goals = db.Column(db.Integer)


class PlayerStat(db.Model):
    """What a player did in one fixture, and the fantasy points we gave for it."""
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    fixture_id = db.Column(db.Integer, db.ForeignKey("fixture.id"), nullable=False)
    minutes = db.Column(db.Integer, default=0)
    goals = db.Column(db.Integer, default=0)
    assists = db.Column(db.Integer, default=0)
    clean_sheet = db.Column(db.Boolean, default=False)
    yellows = db.Column(db.Integer, default=0)
    reds = db.Column(db.Integer, default=0)
    own_goals = db.Column(db.Integer, default=0)
    pens_missed = db.Column(db.Integer, default=0)
    points = db.Column(db.Integer, default=0)
    __table_args__ = (db.UniqueConstraint("player_id", "fixture_id"),)


# ---------- Game side ----------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)


class Squad(db.Model):
    """A user's squad for one gameweek."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    gameweek_id = db.Column(db.Integer, db.ForeignKey("gameweek.id"), nullable=False)
    players = db.relationship("SquadPlayer", backref="squad", cascade="all, delete-orphan")
    __table_args__ = (db.UniqueConstraint("user_id", "gameweek_id"),)


class SquadPlayer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    squad_id = db.Column(db.Integer, db.ForeignKey("squad.id"), nullable=False)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    is_starter = db.Column(db.Boolean, default=True)
    is_captain = db.Column(db.Boolean, default=False)
    player = db.relationship("Player")


class FantasyLeague(db.Model):
    """A private mini-league that friends join with a code."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), nullable=False)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    join_code = db.Column(db.String(8), unique=True, nullable=False)
    members = db.relationship("LeagueMember", backref="league", cascade="all, delete-orphan")


class LeagueMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    league_id = db.Column(db.Integer, db.ForeignKey("fantasy_league.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("league_id", "user_id"),)


class UserGameweekScore(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    gameweek_id = db.Column(db.Integer, db.ForeignKey("gameweek.id"), nullable=False)
    points = db.Column(db.Integer, default=0)
    __table_args__ = (db.UniqueConstraint("user_id", "gameweek_id"),)
