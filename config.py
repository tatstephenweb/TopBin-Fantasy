"""
One place for secrets and settings. Everything is read from the .env file that sits
next to this file, so you never have to type keys into PowerShell again.

    .env  (create it yourself, never share it):
        SPORTMONKS_TOKEN=your-token-here
        # optional, only when you move to PostgreSQL:
        # DATABASE_URL=postgresql://postgres:password@localhost:5432/fantasy
        # SECRET_KEY=any-long-random-string
"""
from pathlib import Path

from dotenv import load_dotenv
import os

# override=True: the .env file always wins over any old value left in a PowerShell window.
load_dotenv(Path(__file__).resolve().parent / ".env", override=True)


def _clean(value):
    return (value or "").strip().strip("\"'")


SPORTMONKS_TOKEN = _clean(os.environ.get("SPORTMONKS_TOKEN"))
DATABASE_URL = _clean(os.environ.get("DATABASE_URL")) or "sqlite:///fantasy.db"
SECRET_KEY = _clean(os.environ.get("SECRET_KEY")) or "dev-change-me"

MISSING_TOKEN_MSG = ("SPORTMONKS_TOKEN is missing. Add this line to the .env file in the "
                     "fantasy_backend folder:  SPORTMONKS_TOKEN=your-token-here")
