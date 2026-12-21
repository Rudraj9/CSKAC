"""Alumni registrations in PostgreSQL.

The connection address comes from the DATABASE_URL environment variable (used by most web hosts)
or from instance/database.txt, which setup_database.py writes.
"""
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

URL_FILE = Path(__file__).resolve().parent / "instance" / "database.txt"
PER_PAGE = 50

TABLES = """
CREATE TABLE IF NOT EXISTS alumni (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    registered_at   timestamptz NOT NULL DEFAULT now(),
    name            text NOT NULL,
    email           text NOT NULL,
    phone           text NOT NULL,
    year_of_passing smallint NOT NULL,
    status          text NOT NULL CHECK (status IN ('Employed', 'Higher studies', 'Self-employed', 'Other')),
    company         text NOT NULL DEFAULT '',
    enrolment_no    text NOT NULL DEFAULT '',
    date_of_birth   date,
    street          text NOT NULL DEFAULT '',
    city            text NOT NULL DEFAULT '',
    state           text NOT NULL DEFAULT '',
    pin_code        text NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS alumni_email_once ON alumni (lower(email));
CREATE INDEX IF NOT EXISTS alumni_year ON alumni (year_of_passing);
"""
FIELDS = ("name", "email", "phone", "year_of_passing", "status", "company", "enrolment_no",
          "date_of_birth", "street", "city", "state", "pin_code")

tables_ready_for = None


class NotConfigured(Exception):
    """No database address has been set up yet."""


class AlreadyRegistered(Exception):
    """This email address is already in the table."""


def address():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if URL_FILE.exists():
        return URL_FILE.read_text(encoding="utf-8").strip()
    raise NotConfigured


def connect():
    """Open a connection. Use it in a with block: it saves on success, undoes on error, then closes."""
    global tables_ready_for
    url = address()
    connection = psycopg.connect(url, connect_timeout=5, row_factory=dict_row)
    connection.execute("SELECT set_config('timezone', 'Asia/Kolkata', false), set_config('statement_timeout', '10s', false)")
    if tables_ready_for != url:
        connection.execute(TABLES)
        tables_ready_for = url
    connection.commit()
    return connection


def add_alumnus(person):
    names = ", ".join(FIELDS)
    values = ", ".join(f"%({f})s" for f in FIELDS)
    with connect() as db:
        added = db.execute(f"INSERT INTO alumni ({names}) VALUES ({values}) "
                           "ON CONFLICT (lower(email)) DO NOTHING RETURNING id", person).fetchone()
    if not added:
        raise AlreadyRegistered


def _filters(search, year, status):
    where, values = ["true"], {}
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("concat_ws(' ', name, email, phone, company, city, enrolment_no) ILIKE %(search)s")
        values["search"] = f"%{escaped}%"
    if year:
        where.append("year_of_passing = %(year)s")
        values["year"] = year
    if status:
        where.append("status = %(status)s")
        values["status"] = status
    return " AND ".join(where), values


def list_alumni(search="", year=None, status="", page=1):
    """Return (people on this page, how many match, years that have registrations)."""
    where, values = _filters(search, year, status)
    with connect() as db:
        total = db.execute(f"SELECT count(*) AS n FROM alumni WHERE {where}", values).fetchone()["n"]
        people = db.execute(f"SELECT * FROM alumni WHERE {where} ORDER BY registered_at DESC, id DESC "
                            "LIMIT %(limit)s OFFSET %(skip)s",
                            {**values, "limit": PER_PAGE, "skip": (page - 1) * PER_PAGE}).fetchall()
        years = [r["year_of_passing"] for r in
                 db.execute("SELECT DISTINCT year_of_passing FROM alumni ORDER BY 1 DESC").fetchall()]
    return people, total, years


def export_alumni(search="", year=None, status=""):
    where, values = _filters(search, year, status)
    with connect() as db:
        return db.execute(f"SELECT * FROM alumni WHERE {where} ORDER BY year_of_passing DESC, name", values).fetchall()


def get_alumnus(person_id):
    with connect() as db:
        return db.execute("SELECT * FROM alumni WHERE id = %s", (person_id,)).fetchone()


def delete_alumnus(person_id):
    with connect() as db:
        return db.execute("DELETE FROM alumni WHERE id = %s", (person_id,)).rowcount == 1
