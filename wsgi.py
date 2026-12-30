"""Start file for web hosts such as alwaysdata. On your own computer, run server.py instead."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from server import app as application  # noqa: E402  (web hosts look for the name "application")
