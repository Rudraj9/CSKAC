# KAC

Website of the Department of Computer Science & IT, Kendrapara Autonomous College.

## Start the website

```
pip install -r requirements.txt     (first time only)
python setup_database.py            (first time only, needs PostgreSQL)
python server.py
```

Open http://127.0.0.1:8000. The first time, the window shows a link for creating the admin account.
After that, sign in at http://127.0.0.1:8000/admin/ or use "Admin login" at the top of the site (on a phone, in the menu).

Forgot the password? Run `python server.py reset-password` and create the account again. Nothing else is lost.

## What the admin can do

| Page | Use it for |
| --- | --- |
| Notices | Title, date, details, PDF or picture, web link. Important notices stay at the top. The latest three show on the home page. |
| Events | The list on News & events. The newest also show on the home page. |
| Study materials | Question papers, notes, lab manuals and timetables for each semester, as a PDF, a picture or a web link. |
| Photos | Albums for each gallery section: Freshers, Farewell, Picnic, Seminars, Pujas and so on. New sections can be added. |
| Faculty | Names, designations, qualifications, photos and contact details. Someone who leaves can be moved to Past faculty. |
| Alumni | Search registrations, download them for Excel, delete wrong entries. |
| Account | Change the password. |

A gallery section appears on the website once it has photos, and a semester once it has study materials.

## Where things are

| Folder or file | Contents |
| --- | --- |
| `*.html`, `css/`, `js/` | The public pages. Edit courses in `academics.html`, and the HOD’s name, photo and message in `index.html` and `about.html`. |
| `cs-syllabus-2025-28.pdf` | The current syllabus (NEP 2020). See "New syllabus" below. |
| `data/content.js` | Notices, events, study materials, albums and faculty, written by the admin area |
| `uploads/` | Photos and PDFs uploaded by the admin |
| PostgreSQL database `KAC` | Alumni registrations, in the table `alumni` |
| `server.py`, `wsgi.py`, `database.py`, `admin/` | The server, its start file for web hosts, the database code and the admin pages |
| `instance/` | Private: password hash, session key, database login, the last 30 versions of `content.js`, deleted files. **Never upload this folder to GitHub.** Git already ignores it. |

The header, menu and footer are repeated in every page, so change them in all nine. The website address, `https://cskac.in`, is in the `<head>` of each one, for link previews and search engines.
`404.html` is the "page not found" page.

## New syllabus

1. Put the new PDF in this folder, next to the pages.
2. Replace the old PDF name with the new one in all nine pages and in `js/site.js` (search for `cs-syllabus-2025-28.pdf`).
3. Update the course tables and credits in `academics.html`, and "What you will study" in `index.html`.
4. Keep the old PDF for students who are still on that course, and link it lower in the list in `academics.html`.

## Put it online

- **With the admin area online:** use a host that runs Python (Flask) and has permanent storage. Point its WSGI setting at `wsgi.py` and turn on HTTPS, which the login needs. Create a PostgreSQL database there and put its address in `instance/database.txt` or in the `DATABASE_URL` environment variable; the table is created automatically. The setup code is in `instance/setup-code.txt`; open `/admin/setup?code=` followed by that code.
  From then on, add notices, events, study materials, photos and faculty only in the online admin area. For changes to the pages, push them to GitHub, run `git pull` on the host and restart the site there.
- **Without it:** any plain web host works, including GitHub Pages. Update the site on the office computer with `python server.py`, then upload the changed `data/` and `uploads/` folders. The pages notice that `server.py` is not running: the admin link is hidden and alumni registration becomes an email.

## Alumni database

`setup_database.py` connects the site to the database `KAC` and gives the site its own login, `kac_site`, which is not an administrator. The connection address is saved in
`instance/database.txt`. Running it again keeps all registrations.

Make a backup now and then. It asks for the `postgres` password:

```cmd
pg_dump -U postgres -d KAC -f "%USERPROFILE%\Documents\alumni-backup.sql"
```

The backup has personal details in it, so keep it out of this folder and off GitHub.
