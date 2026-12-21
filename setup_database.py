"""Connect the website to PostgreSQL. Run once:   python setup_database.py

It asks for the database name (KAC) and the password of your PostgreSQL administrator (usually
"postgres"). It creates the database if it does not exist, then adds:
  - a login called kac_site for the website, which is not an administrator
  - a table called alumni
The administrator password is used once and is not saved. Running this again is safe: it keeps all
registrations and only gives the website a new password.
"""
import getpass
import secrets
import sys
from urllib.parse import quote

import psycopg
from psycopg import sql

import database

DATABASE, LOGIN = "KAC", "kac_site"


class TableClash(Exception):
    """The database already has a different table called alumni."""


def create(host, port, admin, password, name=DATABASE):
    """Return (the exact database name, how many people are registered)."""
    site_password = secrets.token_urlsafe(24)
    with psycopg.connect(host=host, port=port, user=admin, password=password, dbname="postgres",
                         connect_timeout=8, autocommit=True) as db:
        # Encrypted here, so the password never appears in PostgreSQL's logs.
        hidden = db.pgconn.encrypt_password(site_password.encode(), LOGIN.encode(), b"scram-sha-256").decode()
        exists = db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (LOGIN,)).fetchone()
        db.execute(sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
            sql.SQL("ALTER" if exists else "CREATE"), sql.Identifier(LOGIN), sql.Literal(hidden)))
        # PostgreSQL treats KAC and kac as different names, so use the one that is really there.
        found = db.execute("SELECT datname FROM pg_database WHERE lower(datname) = lower(%s) "
                           "ORDER BY datname = %s DESC LIMIT 1", (name, name)).fetchone()
        if found:
            name = found[0]
        else:
            db.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(sql.Identifier(name)))
        db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(name), sql.Identifier(LOGIN)))
    with psycopg.connect(host=host, port=port, user=admin, password=password, dbname=name, connect_timeout=8) as db:
        db.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(LOGIN)))
        table = db.execute("SELECT tableowner FROM pg_tables WHERE schemaname = 'public' AND tablename = 'alumni'").fetchone()
        if table and table[0] != LOGIN:
            raise TableClash
    database.URL_FILE.parent.mkdir(exist_ok=True)
    database.URL_FILE.write_text(f"postgresql://{LOGIN}:{quote(site_password)}@{host}:{port}/{quote(name)}\n", encoding="utf-8")
    with psycopg.connect(database.URL_FILE.read_text(encoding="utf-8").strip(), connect_timeout=8) as db:
        db.execute(database.TABLES)
        return name, db.execute("SELECT count(*) FROM alumni").fetchone()[0]


def ask(question, default):
    return input(f"{question} [{default}]: ").strip() or default


if __name__ == "__main__":
    print("\nConnect the website to PostgreSQL. Press Enter to accept the value in [brackets].\n")
    try:
        name = ask("Database name", DATABASE)
        host, port, admin = ask("PostgreSQL server", "localhost"), ask("Port", "5432"), ask("Administrator name", "postgres")
        for attempt in range(3):
            password = getpass.getpass(f"Password for {admin} (nothing shows while you type): ")
            try:
                name, count = create(host, port, admin, password, name)
                break
            except psycopg.OperationalError as problem:
                if "password" not in str(problem).lower():
                    sys.exit(f"\nCould not connect to PostgreSQL:\n{problem}")
                print("That password was not accepted. Try again.\n")
        else:
            sys.exit("Stopped after three tries. This is the password chosen when PostgreSQL was installed.")
    except TableClash:
        sys.exit(f"\nThe database {name} already has a table called alumni that this website did not make.\n"
                 "Nothing in it was changed. Rename or delete that table in pgAdmin, then run this again.")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelled. Nothing was changed.")
    print(f"\nDone. The website is connected to the database “{name}”, which has {count} registration(s).")
    print("You can close this window.")
