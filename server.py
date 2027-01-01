"""Department website server with an admin area for notices, events, study materials, photos, faculty and alumni.

Run on this computer:   python server.py            then open http://127.0.0.1:8000
Forgot the password:    python server.py reset-password
Host it online:         point the web host's WSGI setting at  wsgi.py

The public pages are plain files. The admin area only changes data/content.js and uploads/.
Alumni registrations are stored in PostgreSQL (see database.py and setup_database.py).
Private files (password hash, session key, backups) stay in instance/ and are never served.
"""
import csv
import io
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from functools import wraps
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows does not have it
    fcntl = None

import psycopg
from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash

import database

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "content.js"
UPLOADS = ROOT / "uploads"
PRIVATE = ROOT / "instance"
ADMIN = PRIVATE / "admin.json"
SETUP_CODE = PRIVATE / "setup-code.txt"
LOCAL = __name__ == "__main__"

PUBLIC_FOLDERS = {"css", "js", "images", "fonts", "data", "uploads"}
PUBLIC_TYPES = {".html", ".css", ".js", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg",
                ".webp", ".ico", ".woff", ".woff2", ".ttf", ".eot", ".txt", ".xml"}
MAX_PIXELS, MAX_PIXELS_JPEG = 10_000_000, 80_000_000  # a large JPEG can be opened at a reduced size
PHOTO_WIDTH, THUMB_WIDTH = 1600, 720

app = Flask(__name__, static_folder=None, template_folder="admin/templates")
thread_lock = threading.RLock()


@contextmanager
def lock():
    """Hold this while changing the site, so that two saves at the same moment are both kept."""
    with thread_lock:
        if fcntl and request.method == "POST":  # a web host may run several copies of this program
            with open(PRIVATE / "save.lock", "w") as file:
                fcntl.flock(file, fcntl.LOCK_EX)  # released when the file closes
                yield
        else:
            yield


# ---------- Private files ----------

def private_text(path, make):
    PRIVATE.mkdir(exist_ok=True)
    if not path.exists():
        path.write_text(make(), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def admin_account():
    return json.loads(ADMIN.read_text(encoding="utf-8")) if ADMIN.exists() else None


def save_account(username, password):
    PRIVATE.mkdir(exist_ok=True)
    ADMIN.write_text(json.dumps({"username": username, "password": generate_password_hash(password),
                                 "stamp": secrets.token_hex(8)}), encoding="utf-8")


app.config.update(
    SECRET_KEY=private_text(PRIVATE / "secret-key.txt", lambda: secrets.token_hex(32)),
    MAX_CONTENT_LENGTH=150 * 1024 * 1024,
    SESSION_COOKIE_NAME="kac_admin",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=not LOCAL,  # hosted sites must use https
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)


# ---------- Site content ----------

def load():
    text = DATA.read_text(encoding="utf-8")
    data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    data.setdefault("materials", [])  # files saved before these pages existed do not have them
    data.setdefault("faculty", [])
    return data


def save(data):
    """Write the new content safely and keep the last 30 versions in instance/backups."""
    backups = PRIVATE / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DATA, backups / f"content-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}.js")
    for old in sorted(backups.glob("content-*.js"))[:-30]:
        old.unlink(missing_ok=True)
    temp = DATA.with_suffix(".tmp")
    temp.write_text("window.SITE = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n",
                    encoding="utf-8", newline="\n")
    for attempt in range(10):
        try:
            os.replace(temp, DATA)
            return
        except PermissionError:  # OneDrive or antivirus is holding the file for a moment
            time.sleep(0.2)
    raise OSError("data/content.js is in use by another program")


def find(items, item_id):
    for item in items:
        if item["id"] == item_id:
            return item
    abort(404)


def new_id():
    return secrets.token_hex(6)


class BadInput(Exception):
    """Shown to the admin as a message on the form."""


def text_field(name, label, limit, required=False):
    value = request.form.get(name, "").replace("\r\n", "\n").strip()
    if required and not value:
        raise BadInput(f"Enter the {label}.")
    if len(value) > limit:
        raise BadInput(f"The {label} is too long. Keep it under {limit} characters.")
    return value


def date_field(required=True):
    value = request.form.get("date", "").strip()
    if not value and not required:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise BadInput("Choose a date.") from None


def link_field():
    value = text_field("link", "link", 500)
    if value and not re.match(r"https?://[^\s]+\.[^\s]+$", value):
        raise BadInput("The link must start with http:// or https://")
    return value


def chosen(name):
    return [f for f in request.files.getlist(name) if f and f.filename]


def store_photo(upload, alt):
    """Check it is a real picture, shrink it, turn it upright and drop hidden data such as GPS."""
    problem = f"“{upload.filename}” is not a picture this site can use. Use JPG, PNG or WebP."
    try:
        with Image.open(upload.stream, formats=("JPEG", "PNG", "WEBP", "GIF")) as im:
            if im.width * im.height > (MAX_PIXELS_JPEG if im.format in ("JPEG", "MPO") else MAX_PIXELS):  # some phones make MPO
                raise BadInput(f"“{upload.filename}” is too large. Save it as a smaller JPG.")
            # Shrink it before anything else. A web host may give the whole site only 256 MB of memory.
            shrink = max(im.size) / (PHOTO_WIDTH * 1.5)
            if shrink > 1:
                im.draft(None, [max(1, int(side / shrink)) for side in im.size])
            if im.mode in ("1", "P"):
                im = im.convert("RGBA")
            im.thumbnail((PHOTO_WIDTH, PHOTO_WIDTH), Image.Resampling.LANCZOS)
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA"):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, "white")
                flat.paste(im, mask=im.getchannel("A"))
                im = flat
            im = im.convert("RGB")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise BadInput(problem) from None
    folder = UPLOADS / "photos"
    folder.mkdir(parents=True, exist_ok=True)
    photo_id = new_id()
    im.save(folder / f"{photo_id}.jpg", quality=84, optimize=True, progressive=True)
    size = im.size
    im.thumbnail((THUMB_WIDTH, THUMB_WIDTH), Image.Resampling.LANCZOS)
    im.save(folder / f"{photo_id}-small.jpg", quality=80, optimize=True, progressive=True)
    return {"id": photo_id, "src": f"uploads/photos/{photo_id}.jpg",
            "thumb": f"uploads/photos/{photo_id}-small.jpg", "w": size[0], "h": size[1], "alt": alt}


def store_photos(uploads, alt):
    """Store all of them or none of them."""
    done = []
    try:
        for upload in uploads:
            done.append(store_photo(upload, alt))
    except BadInput:
        for photo in done:
            discard(photo)
        raise
    return done


def store_file(upload, folder):
    """Store a PDF in uploads/<folder>. A picture is stored with the other photos."""
    if upload.filename.lower().endswith(".pdf"):
        if upload.stream.read(5) != b"%PDF-":
            raise BadInput(f"“{upload.filename}” is not a valid PDF.")
        upload.stream.seek(0)
        (UPLOADS / folder).mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^a-z0-9]+", "-", Path(upload.filename).stem.lower()).strip("-")[:50] or folder
        name = f"{stem}-{new_id()}.pdf"
        upload.save(UPLOADS / folder / name)
        return f"uploads/{folder}/{name}"
    if not upload.mimetype.startswith("image/"):  # Word and PowerPoint files, for example
        raise BadInput(f"“{upload.filename}” cannot be used here. Save it as a PDF, or enter a web link to it.")
    return store_photo(upload, "")["src"]


def discard(*items):
    """Move uploaded files out of the website. They are kept in instance/deleted in case of a mistake."""
    for item in items:
        if isinstance(item, dict):
            paths = [item.get("src"), item.get("thumb")]
        else:
            paths = [item, item.replace(".jpg", "-small.jpg")] if item else []
        for rel in dict.fromkeys(paths):
            if not rel or not rel.startswith("uploads/"):
                continue  # pictures that came with the site may be used on other pages
            source = (ROOT / rel).resolve()
            if source.is_file() and UPLOADS in source.parents:
                move_to_bin(source)


def move_to_bin(source):
    bin_ = PRIVATE / "deleted"
    bin_.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        try:
            os.replace(source, bin_ / source.name)
            return
        except OSError:  # another program has it open; tidy_uploads() tries again at the next start
            time.sleep(0.1)


def tidy_uploads():
    """At start-up, remove uploads that nothing on the website uses any more."""
    used = DATA.read_text(encoding="utf-8")
    for path in UPLOADS.rglob("*"):
        if path.is_file() and path.name not in used and "-small." not in path.name and time.time() - path.stat().st_mtime > 3600:
            move_to_bin(path)


# ---------- Signing in ----------

failures = {}


def visitor():
    if not LOCAL and request.headers.get("X-Forwarded-For"):
        return request.headers["X-Forwarded-For"].split(",")[-1].strip()
    return request.remote_addr


def too_many_failures():
    recent = [t for t in failures.get(visitor(), []) if time.time() - t < 600]
    failures[visitor()] = recent
    return len(recent) >= 8


def signed_in():
    account = admin_account()
    return bool(account and session.get("stamp") == account["stamp"])


def sign_in(account):
    session.clear()
    session.permanent = True
    session["stamp"] = account["stamp"]


def admin_only(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not signed_in():
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def form_token():
    if "token" not in session:
        session["token"] = secrets.token_hex(16)
    return session["token"]


@app.before_request
def check_form_token():
    if request.method == "POST" and request.endpoint != "register_alumnus":  # that form is open to everyone
        sent = request.form.get("token", "")
        if not sent or not secrets.compare_digest(sent.encode(), session.get("token", "").encode()):
            flash("The page had expired. Please try again.", "bad")
            return redirect(request.path if request.path.endswith(("/login", "/setup")) else url_for("admin_home"))


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    if request.path.startswith("/admin"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
    return response


@app.context_processor
def template_helpers():
    return {"token": form_token, "signed_in": signed_in(), "today": date.today().isoformat()}


@app.template_filter("nice_date")
def nice_date(item):
    if item.get("label"):
        return item["label"]
    if not item.get("date"):
        return "No date"
    d = date.fromisoformat(item["date"])
    return f"{d.day} {d:%B %Y}"


def password_problem(password, again):
    if len(password) < 10:
        return "Use at least 10 characters for the password."
    if password != again:
        return "The two passwords do not match."
    return None


@app.route("/admin/setup", methods=["GET", "POST"])
def setup():
    if admin_account():
        return redirect(url_for("login"))
    code = private_text(SETUP_CODE, lambda: secrets.token_urlsafe(18))
    sent = request.values.get("code", "")
    if not secrets.compare_digest(sent.encode(), code.encode()):
        return render_template("message.html", title="Admin account not set up",
                               text="Open the setup link shown in the window where the server was started."), 403
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        problem = password_problem(request.form.get("password", ""), request.form.get("again", ""))
        if not 3 <= len(username) <= 40:
            problem = "Use 3 to 40 characters for the username."
        if problem:
            flash(problem, "bad")
        else:
            save_account(username, request.form["password"])
            SETUP_CODE.unlink(missing_ok=True)
            sign_in(admin_account())
            flash("Your admin account is ready.", "good")
            return redirect(url_for("notices"))
    return render_template("setup.html", code=code, username=request.form.get("username", ""))


@app.route("/admin/login", methods=["GET", "POST"])
def login():
    account = admin_account()
    if not account:
        return redirect(url_for("setup"))
    if signed_in():
        return redirect(url_for("notices"))
    if request.method == "POST":
        if too_many_failures():
            flash("Too many attempts. Wait 10 minutes and try again.", "bad")
        else:
            right_password = check_password_hash(account["password"], request.form.get("password", ""))
            right_name = secrets.compare_digest(request.form.get("username", "").strip().lower().encode(),
                                                account["username"].lower().encode())
            if right_password and right_name:
                failures.pop(visitor(), None)
                sign_in(account)
                return redirect(url_for("notices"))
            failures.setdefault(visitor(), []).append(time.time())
            flash("The username or password is wrong.", "bad")
    return render_template("login.html", username=request.form.get("username", ""))


@app.post("/admin/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/admin/account", methods=["GET", "POST"])
@admin_only
def account():
    current = admin_account()
    if request.method == "POST":
        if not check_password_hash(current["password"], request.form.get("current", "")):
            problem = "Your current password is wrong."
        else:
            problem = password_problem(request.form.get("password", ""), request.form.get("again", ""))
        if problem:
            flash(problem, "bad")
        else:
            save_account(current["username"], request.form["password"])
            sign_in(admin_account())  # other signed-in computers are signed out
            flash("Password changed.", "good")
            return redirect(url_for("account"))
    return render_template("account.html", username=current["username"])


@app.get("/admin/")
@app.get("/admin")
@app.get("/admin/index.html")
def admin_home():
    return redirect(url_for("notices" if signed_in() else "login"))


# ---------- Notices ----------

def newest_first(items):
    return sorted(items, key=lambda i: i.get("date") or "", reverse=True)


@app.route("/admin/notices", methods=["GET", "POST"])
@app.route("/admin/notices/<item_id>", methods=["GET", "POST"])
@admin_only
def notices(item_id=None):
    with lock():
        data = load()
        item = find(data["notices"], item_id) if item_id else None
        values = item or {"date": date.today().isoformat()}
        if request.method == "POST":
            values = {**values, **request.form.to_dict()}
            try:
                new = {"id": item_id or new_id(), "title": text_field("title", "title", 150, True),
                       "date": date_field(), "text": text_field("text", "details", 3000),
                       "link": link_field(), "important": "important" in request.form,
                       "file": item.get("file", "") if item else ""}
                values["important"], values["file"] = new["important"], new["file"]
                old_file = new["file"]
                if "remove_file" in request.form:
                    new["file"] = ""
                if chosen("file"):
                    new["file"] = store_file(chosen("file")[0], "notices")
                if item:
                    data["notices"][data["notices"].index(item)] = new
                else:
                    data["notices"].append(new)
                save(data)
                if old_file != new["file"]:
                    discard(old_file)
                flash("Notice saved. It is on the website now.", "good")
                return redirect(url_for("notices"))
            except BadInput as problem:
                flash(str(problem), "bad")
    return render_template("notices.html", items=newest_first(data["notices"]), item=values, editing=item_id)


@app.post("/admin/notices/<item_id>/delete")
@admin_only
def delete_notice(item_id):
    with lock():
        data = load()
        item = find(data["notices"], item_id)
        data["notices"].remove(item)
        save(data)
        discard(item.get("file"))
    flash("Notice deleted.", "good")
    return redirect(url_for("notices"))


# ---------- Events ----------

@app.route("/admin/events", methods=["GET", "POST"])
@app.route("/admin/events/<item_id>", methods=["GET", "POST"])
@admin_only
def events(item_id=None):
    with lock():
        data = load()
        item = find(data["events"], item_id) if item_id else None
        values = item or {"date": date.today().isoformat()}
        if request.method == "POST":
            values = {**values, **request.form.to_dict()}
            try:
                new = {"id": item_id or new_id(), "date": date_field(),
                       "label": text_field("label", "date text", 40),
                       "title": text_field("title", "title", 150, True),
                       "text": text_field("text", "description", 3000, True),
                       "photo": item["photo"] if item else None}
                old_photo = new["photo"]
                if "remove_photo" in request.form:
                    new["photo"] = None
                if chosen("photo"):
                    new["photo"] = store_photo(chosen("photo")[0], new["title"])
                if item:
                    data["events"][data["events"].index(item)] = new
                else:
                    data["events"].append(new)
                save(data)
                if old_photo and old_photo != new["photo"]:
                    discard(old_photo)
                flash("Event saved. It is on the website now.", "good")
                return redirect(url_for("events"))
            except BadInput as problem:
                flash(str(problem), "bad")
                values["photo"] = item["photo"] if item else None
    return render_template("events.html", items=newest_first(data["events"]), item=values, editing=item_id)


@app.post("/admin/events/<item_id>/delete")
@admin_only
def delete_event(item_id):
    with lock():
        data = load()
        item = find(data["events"], item_id)
        data["events"].remove(item)
        save(data)
        discard(item.get("photo"))
    flash("Event deleted.", "good")
    return redirect(url_for("events"))


# ---------- Study materials ----------

SEMESTERS = range(1, 9)  # semesters 7 and 8 are for four-year degrees
MATERIAL_TYPES = ("Question papers", "Notes", "Lab manuals", "Timetables", "Other")
KEPT_FIELDS = ("semester", "kind", "year")  # filled in again after saving, to add several files quickly


def website_order(item):
    """Semester, then type, then subject. Materials for all semesters (0) come last."""
    kind = item["kind"]
    place = MATERIAL_TYPES.index(kind) if kind in MATERIAL_TYPES else len(MATERIAL_TYPES)
    return item["semester"] or 99, place, item["subject"].lower()


def material_fields():
    semester, kind = request.form.get("semester", ""), request.form.get("kind", "")
    if semester not in [str(s) for s in (*SEMESTERS, 0)]:
        raise BadInput("Choose a semester.")
    if kind not in MATERIAL_TYPES:
        raise BadInput("Choose a type.")
    return {"semester": int(semester), "kind": kind, "title": text_field("title", "title", 150, True),
            "subject": text_field("subject", "subject", 100), "year": text_field("year", "year or session", 20),
            "link": link_field()}


@app.route("/admin/materials", methods=["GET", "POST"])
@app.route("/admin/materials/<item_id>", methods=["GET", "POST"])
@admin_only
def materials(item_id=None):
    with lock():
        data = load()
        item = find(data["materials"], item_id) if item_id else None
        values = item or {key: request.args.get(key, "") for key in KEPT_FIELDS}
        if request.method == "POST":
            values = {**(item or {}), **request.form.to_dict()}
            try:
                kept = item if item and "remove_file" not in request.form else {"file": "", "size": 0}
                new = {"id": item_id or new_id(), **material_fields(),
                       "date": item["date"] if item else date.today().isoformat(),
                       "file": kept["file"], "size": kept["size"]}
                upload = chosen("file")
                if not (upload or new["file"] or new["link"]):
                    raise BadInput("Choose a file or enter a web link.")
                if (upload or new["file"]) and new["link"]:
                    raise BadInput("Use a file or a web link, not both.")
                if upload:
                    new["file"] = store_file(upload[0], "materials")
                    new["size"] = (ROOT / new["file"]).stat().st_size
                items = [m for m in data["materials"] if m is not item] + [new]
                items.sort(key=lambda m: (m["year"], m["date"]), reverse=True)  # newest first in each subject
                items.sort(key=website_order)
                data["materials"] = items
                save(data)
                if item and item["file"] != new["file"]:
                    discard(item["file"])
                flash("Study material saved. It is on the website now.", "good")
                return redirect(url_for("materials", **({} if item else {key: new[key] for key in KEPT_FIELDS})))
            except BadInput as problem:
                flash(str(problem), "bad")
    groups = {}
    for m in data["materials"]:
        groups.setdefault(m["semester"], []).append(m)
    return render_template("materials.html", groups=groups, item=values, editing=item_id,
                           semesters=(*SEMESTERS, 0), types=MATERIAL_TYPES,
                           subjects=sorted({m["subject"] for m in data["materials"] if m["subject"]}))


@app.post("/admin/materials/<item_id>/delete")
@admin_only
def delete_material(item_id):
    with lock():
        data = load()
        item = find(data["materials"], item_id)
        data["materials"].remove(item)
        save(data)
        discard(item["file"])
    flash("Study material deleted.", "good")
    return redirect(url_for("materials"))


# ---------- Photos ----------

def album_fields(data):
    """Read the album form. A new section is added to data when one is typed in."""
    title = text_field("title", "event name", 100, True)
    when, label = date_field(required=False), text_field("label", "date text", 40)
    name = text_field("new_section", "section name", 40)
    section = request.form.get("section", "")
    if name:
        same = [s for s in data["sections"] if s["name"].lower() == name.lower()]
        section = same[0]["id"] if same else new_id()
        if not same:
            data["sections"].append({"id": section, "name": name})
    elif section not in [s["id"] for s in data["sections"]]:
        raise BadInput("Choose a gallery section.")
    return {"section": section, "title": title, "date": when, "label": label}


@app.route("/admin/photos", methods=["GET", "POST"])
@admin_only
def photos():
    with lock():
        data = load()
        values = {}
        if request.method == "POST":
            values = request.form.to_dict()
            try:
                fields = album_fields(data)
                if not chosen("photos"):
                    raise BadInput("Choose at least one photo.")
                added = store_photos(chosen("photos"), fields["title"])
                data["albums"].append({"id": new_id(), **fields, "photos": added})
                save(data)
                flash(f"Album created with {len(added)} photo{'s' if len(added) != 1 else ''}. It is in the gallery now.", "good")
                return redirect(url_for("photos"))
            except BadInput as problem:
                flash(str(problem), "bad")
                data = load()
    groups = [(s, newest_first([a for a in data["albums"] if a["section"] == s["id"]])) for s in data["sections"]]
    return render_template("photos.html", groups=groups, sections=data["sections"], item=values)


@app.route("/admin/photos/<item_id>", methods=["GET", "POST"])
@admin_only
def album(item_id):
    with lock():
        data = load()
        item = find(data["albums"], item_id)
        values = item
        if request.method == "POST":
            values = {**item, **request.form.to_dict(), "photos": item["photos"]}
            try:
                fields = album_fields(data)
                added = store_photos(chosen("photos"), fields["title"])
                item.update(fields)
                item["photos"].extend(added)
                save(data)
                flash("Album saved." + (f" {len(added)} added." if added else ""), "good")
                return redirect(url_for("album", item_id=item_id))
            except BadInput as problem:
                flash(str(problem), "bad")
                data = load()
    return render_template("album.html", item=values, sections=data["sections"])


@app.post("/admin/photos/<item_id>/delete")
@admin_only
def delete_album(item_id):
    with lock():
        data = load()
        item = find(data["albums"], item_id)
        data["albums"].remove(item)
        save(data)
        discard(*item["photos"])
    flash("Album deleted.", "good")
    return redirect(url_for("photos"))


@app.post("/admin/photos/<item_id>/<photo_id>/<action>")
@admin_only
def change_photo(item_id, photo_id, action):
    with lock():
        data = load()
        photo_list = find(data["albums"], item_id)["photos"]
        photo = find(photo_list, photo_id)
        if action == "delete" and len(photo_list) == 1:
            flash("This is the only photo. Delete the whole album instead.", "bad")
        elif action in ("delete", "cover"):
            photo_list.remove(photo)
            if action == "cover":
                photo_list.insert(0, photo)
            save(data)
            if action == "delete":
                discard(photo)
            flash("Photo deleted." if action == "delete" else "Cover photo changed.", "good")
        else:
            abort(404)
    return redirect(url_for("album", item_id=item_id))


@app.errorhandler(413)
def too_large(_):
    return render_template("message.html", title="Those files are too large",
                           text="Upload smaller files, or fewer at a time. The limit is 150 MB in one go."), 413


# ---------- Faculty ----------

FACULTY_GROUPS = {"head": "Head of Department", "lecturer": "Lecturers", "lab": "Laboratory staff", "past": "Past faculty"}


def faculty_fields():
    group = request.form.get("group", "")
    if group not in FACULTY_GROUPS:
        raise BadInput("Choose a section.")
    person = {"group": group, "name": text_field("name", "name", 100, True),
              "role": text_field("role", "designation", 100, True),
              "qualification": text_field("qualification", "qualification", 150),
              "email": text_field("email", "email", 200), "phone": text_field("phone", "mobile number", 20),
              "link": link_field()}
    if person["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]+", person["email"]):
        raise BadInput("Check the email address.")
    if person["phone"] and not (re.fullmatch(r"[0-9+ ()-]+", person["phone"]) and
                                re.fullmatch(r"(91|0)?[0-9]{10}", re.sub(r"[^0-9]", "", person["phone"]))):
        raise BadInput("Check the mobile number. It should have 10 digits.")
    if group == "past":  # anyone can read content.js, so these are not kept there
        person["email"] = person["phone"] = ""
    return person


@app.route("/admin/faculty", methods=["GET", "POST"])
@app.route("/admin/faculty/<item_id>", methods=["GET", "POST"])
@admin_only
def faculty(item_id=None):
    with lock():
        data = load()
        item = find(data["faculty"], item_id) if item_id else None
        values = item or {"group": "lecturer"}
        if request.method == "POST":
            values = {**values, **request.form.to_dict(), "photo": item["photo"] if item else None}
            try:
                new = {"id": item_id or new_id(), **faculty_fields(), "photo": values["photo"]}
                if "remove_photo" in request.form:
                    new["photo"] = None
                if chosen("photo"):
                    new["photo"] = store_photo(chosen("photo")[0], "")
                if new["photo"]:
                    new["photo"] = {**new["photo"], "alt": f"Portrait of {new['name']}"}
                if item and item["group"] == new["group"]:
                    data["faculty"][data["faculty"].index(item)] = new
                else:  # new people, and people who change section, go to the end of the section
                    data["faculty"] = [p for p in data["faculty"] if p is not item] + [new]
                save(data)
                if item and item["photo"] and (not new["photo"] or new["photo"]["id"] != item["photo"]["id"]):
                    discard(item["photo"])
                flash(f"{new['name']} is saved under {FACULTY_GROUPS[new['group']]}. It is on the website now.", "good")
                return redirect(url_for("faculty"))
            except BadInput as problem:
                flash(str(problem), "bad")
    groups = [(name, [p for p in data["faculty"] if p["group"] == key]) for key, name in FACULTY_GROUPS.items()]
    return render_template("faculty.html", groups=groups, sections=FACULTY_GROUPS, item=values, editing=item_id)


@app.post("/admin/faculty/<item_id>/up")
@admin_only
def move_faculty_up(item_id):
    with lock():
        data = load()
        people = data["faculty"]
        item = find(people, item_id)
        place = people.index(item)
        above = [i for i, p in enumerate(people[:place]) if p["group"] == item["group"]]
        if above:
            people[place], people[above[-1]] = people[above[-1]], item
            save(data)
            flash("Order changed.", "good")
    return redirect(url_for("faculty"))


@app.post("/admin/faculty/<item_id>/delete")
@admin_only
def delete_faculty(item_id):
    with lock():
        data = load()
        item = find(data["faculty"], item_id)
        data["faculty"].remove(item)
        save(data)
        discard(item["photo"])
    flash(f"{item['name']} has been removed from the website.", "good")
    return redirect(url_for("faculty"))


# ---------- Alumni ----------

STATUSES = ("Employed", "Higher studies", "Self-employed", "Other")
FIRST_YEAR = 2014  # the first B.Sc. (Honours) batch joined in 2011
registrations = {}


def alumni_form():
    """Check the public registration form and return the values for the database."""
    def value(name, label, limit, required=False):
        text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", request.form.get(name, "")).split())
        if required and not text:
            raise BadInput(f"Enter your {label}.")
        if len(text) > limit:
            raise BadInput(f"Your {label} is too long.")
        return text

    person = {"name": value("name", "full name", 100, True), "email": value("email", "email", 200, True),
              "phone": value("phone", "phone number", 20, True), "company": value("company", "company name", 150),
              "enrolment_no": value("enrolment_no", "enrolment number", 40), "street": value("street", "street address", 200),
              "city": value("city", "city", 80), "state": value("state", "state", 80), "pin_code": value("pin_code", "PIN code", 12)}
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]+", person["email"]):
        raise BadInput("Check your email address.")
    if not re.fullmatch(r"\+?[\d\s()-]+", person["phone"]) or not 7 <= len(re.sub(r"\D", "", person["phone"])) <= 15:
        raise BadInput("Check your phone number.")
    year = value("year_of_passing", "year of passing", 4, True)
    if not re.fullmatch(r"[0-9]{4}", year) or not FIRST_YEAR <= int(year) <= date.today().year:
        raise BadInput("Choose your year of passing.")
    person["year_of_passing"] = int(year)
    person["status"] = value("status", "current status", 20)
    if person["status"] not in STATUSES:
        raise BadInput("Choose what you are doing now.")
    if person["status"] == "Higher studies":
        person["company"] = ""
    born = value("date_of_birth", "date of birth", 10)
    try:
        person["date_of_birth"] = date.fromisoformat(born) if born else None
    except ValueError:
        raise BadInput("Check your date of birth.") from None
    if born and not 1950 <= person["date_of_birth"].year <= date.today().year - 15:
        raise BadInput("Check your date of birth.")
    return person


@app.post("/api/alumni")
def register_alumnus():
    request.max_content_length = 64 * 1024
    if request.form.get("website"):  # a hidden box that only spam programs fill in
        return jsonify(ok=True)
    recent = [t for t in registrations.get(visitor(), []) if time.time() - t < 3600]
    if len(recent) >= 60:  # high enough for an alumni meet on one Wi-Fi connection
        return jsonify(ok=False, message="Too many registrations from this connection. Try again in an hour."), 429
    try:
        database.add_alumnus(alumni_form())
    except BadInput as problem:
        return jsonify(ok=False, message=str(problem)), 400
    except database.AlreadyRegistered:
        return jsonify(ok=False, message="This email address is already registered. To change your details, "
                                         "write to hod.cs.kac@gmail.com."), 409
    registrations[visitor()] = recent + [time.time()]
    return jsonify(ok=True)


def alumni_filters():
    year = request.args.get("year", "")
    status = request.args.get("status", "")
    return {"search": request.args.get("search", "").replace("\x00", "").strip()[:100],
            "year": int(year) if re.fullmatch(r"[0-9]{4}", year) else None,
            "status": status if status in STATUSES else ""}


@app.get("/admin/alumni")
@admin_only
def alumni():
    filters = alumni_filters()
    page = request.args.get("page", "1")
    page = int(page) if re.fullmatch(r"[1-9][0-9]{0,4}", page) else 1
    people, total, years = database.list_alumni(**filters, page=page)
    pages = max(1, -(-total // database.PER_PAGE))
    if page > pages:
        return redirect(url_for("alumni", **filters, page=pages))
    return render_template("alumni.html", people=people, total=total, years=years, statuses=STATUSES,
                           filters=filters, page=page, pages=pages)


@app.get("/admin/alumni.csv")
@admin_only
def alumni_csv():
    columns = [("registered_at", "Registered"), ("name", "Name"), ("email", "Email"), ("phone", "Phone"),
               ("year_of_passing", "Year of passing"), ("status", "Now"), ("company", "Company"),
               ("enrolment_no", "Enrolment no."), ("date_of_birth", "Date of birth"), ("street", "Street"),
               ("city", "City"), ("state", "State"), ("pin_code", "PIN code")]

    def cell(value):
        if hasattr(value, "strftime"):
            return value.strftime("%Y-%m-%d")
        text = "" if value is None else str(value)
        return "'" + text if text.startswith(("=", "+", "-", "@")) else text  # Excel must not run it as a formula

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([title for _, title in columns])
    for person in database.export_alumni(**alumni_filters()):
        writer.writerow([cell(person[key]) for key, _ in columns])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=alumni-{date.today().isoformat()}.csv"})


@app.get("/admin/alumni/<int:person_id>")
@admin_only
def alumnus(person_id):
    if person_id > 2_147_483_647:
        abort(404)
    return render_template("alumnus.html", person=database.get_alumnus(person_id) or abort(404))


@app.post("/admin/alumni/<int:person_id>/delete")
@admin_only
def delete_alumnus(person_id):
    if person_id > 2_147_483_647 or not database.delete_alumnus(person_id):
        abort(404)
    flash("Registration deleted.", "good")
    return redirect(url_for("alumni"))


@app.errorhandler(database.NotConfigured)
@app.errorhandler(psycopg.Error)
def database_problem(problem):
    not_set_up = isinstance(problem, database.NotConfigured)
    app.logger.error("Alumni database: %s", "not set up. Run: python setup_database.py" if not_set_up else problem)
    if request.path.startswith("/api/"):
        return jsonify(ok=False), 503
    text = ("Run “python setup_database.py” in the website folder, then open this page again." if not_set_up
            else "Check that PostgreSQL is running, then open this page again. The reason is shown in the server window.")
    return render_template("message.html", title="The alumni database is not connected", text=text), 503


# ---------- Public website ----------

@app.get("/")
@app.get("/<path:name>")
def public(name="index.html"):
    if name == "login.html":
        return redirect(url_for("login"))
    parts = name.split("/")
    allowed = (len(parts) == 1 or parts[0] in PUBLIC_FOLDERS) and Path(name).suffix.lower() in PUBLIC_TYPES
    if not allowed or any(p.startswith(".") for p in parts):
        abort(404)
    response = send_from_directory(ROOT, name)
    if Path(name).suffix in (".html", ".js", ".css"):
        response.headers["Cache-Control"] = "no-cache"  # visitors always see the latest notices
    if Path(name).suffix == ".html":
        response.set_cookie("kac_server", "1", samesite="Lax")  # the pages show the admin link and save registrations
    return response


@app.errorhandler(404)
def missing(problem):
    if request.path.startswith(("/admin", "/api/")):
        return problem
    return (ROOT / "404.html").read_text(encoding="utf-8"), 404


tidy_uploads()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    if sys.argv[1:] == ["reset-password"]:
        ADMIN.unlink(missing_ok=True)
        print("The old admin account has been removed. Notices, events and photos are not affected.")
    print(f"\nWebsite:      http://127.0.0.1:{port}/")
    if admin_account():
        print(f"Admin login:  http://127.0.0.1:{port}/admin/")
    else:
        setup_code = private_text(SETUP_CODE, lambda: secrets.token_urlsafe(18))
        print(f"Create the admin account here:\n  http://127.0.0.1:{port}/admin/setup?code={setup_code}")
    print("\nKeep this window open while you use the site. Press Ctrl+C to stop.\n", flush=True)
    app.run(host="127.0.0.1", port=port, threaded=True)
