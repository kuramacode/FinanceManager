"""Run the isolated teaching demo on localhost:5001."""
from pathlib import Path
import secrets

from app import create_app
from app.config import Config
from app.utils.database import sqlite_uri_for_path

demo_path = Path(__file__).resolve().parent / "instance" / "demo.db"
if not demo_path.is_file():
    raise SystemExit("Create the demo first: python -m app.utils.prepare_demo")

app = create_app({
    "SQLALCHEMY_DATABASE_URI": sqlite_uri_for_path(demo_path),
    "SECRET_KEY": Config.SECRET_KEY or secrets.token_hex(32),
    "DEMO_MODE": True,
})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)
