# Reloading Log

A self-hosted reloading log: load recipes, component inventory, firearms, and range performance, with
ShotMarker target data and Garmin Xero chronograph files linked to each session. Flask + SQLite on the
back, a single-page vanilla JS front end, no build step.

How to use it, step by step: the **[user manual](docs/USER_MANUAL.md)**.

- **Loads** – recipes with lot numbers, searchable and sortable; prints a 50×30 mm PDF label for a Niimbot printer.
- **Inventory** – bullets, brass, primers and powder; building a load can draw stock down, with a prompt if you are short.
  - **Cost**: each item keeps an average cost per unit (each, or per lb / oz / g). Enter it on the item, or use the cart button to add stock with the price paid: the cost becomes the average over the stock on hand and the new stock, by quantity (no lot tracking; stock with no known cost counts at the new price, and stock added without a price leaves the cost alone). When a load is built, its **cost per round** is worked out from those averages and kept with the load, so later purchases don't change it. Settings choose which parts count (bullets, primers and powder on; brass off, since it is reused), and **Work out costs** fills in a cost once for loads built before cost tracking, from today's averages (loads that have a cost are not changed, unless **Recalculate every load** is ticked). A part with no cost is left out and the cost is marked `*`; tap it to see which.
- **Firearms** – barrel length, twist (entered as `1:x`), caliber, notes, and a round count for barrel life. Each entry is treated as a barrel (fitting a new barrel means adding a new entry). Its rounds are the ones it had before the app, plus its performance sessions (sighters included), plus match stages scored by hand, plus a log for anything fired elsewhere. Set an expected barrel life and the Rounds column turns amber at 80% and red at 100%.
  - **Lands** (ruler button): where each bullet touches the lands, as CBTO and COAL at touch, one entry per bullet. Pick the bullet from inventory or type it; it is kept as text. Two bullets are the same when they share a name ("maker bullet" or the bullet alone, capitals aside, spelling exact) and their maker and weight agree wherever both are filled in. Each entry is flagged "not in inventory" when no inventory bullet matches it, and says how many loads use it ("no load uses this bullet" usually means a spelling difference). A session whose load has a base to ogive (BTO) and whose rifle lists that bullet shows its **jump** (touch CBTO minus BTO; negative shows as a jam) in the viewer, in the compare cards, and in an optional Performance column. If more than one entry could be the load's bullet (say the load has no weight and the rifle lists 140 and 147 gr), it shows "Jump ?" instead of guessing.
- **Performance** – range sessions per lot: velocity, group, score, position, notes.
  - Import a **ShotMarker** export (`.tar`) to get shot positions, scores, and a shot viewer with zoom, hover details, and stats for checked shots.
  - Change a session's target face afterwards and its shots are scored again from their saved positions on the new face, with the same rule the ShotMarker software uses (a shot takes the first ring, working outwards, that its bullet reaches; a hit on the board outside every ring scores the board's value; off the board scores nothing). It reproduces ShotMarker's own scores exactly on the test data. Faces scored with an outline instead of rings are supported too: Target Rifle D / F, and the older "TRD", are scored by whether the bullet touches the outline, drawn in the viewer, and show a plain total. Those two follow the device software's rules but have not yet been checked against a real session. ShotMarker's score is never overwritten: the viewer, the Performance table and the session pickers show both, and a match stage takes the re-score.
  - The viewer plots the **group center** (blue cross, with a line from the aiming point) and gives its offset in the chosen unit, for example "0.6 MOA low · 0.5 MOA right". It is computed from the ticked shots.
  - **Rapid-fire timing**: the viewer shows first-to-last-shot time and the gaps between shots. ShotMarker does not record the start command, so the time to the first shot is unknown. Where a stage has a time limit (set per stage in a course or match as seconds, "20 min" or "1:30"; rapid sitting 60 s and prone 70 s are filled in once on upgrade; changing a course's limit updates matches entered on it), the viewer shows it, flags a string that went over it even before counting the time to the first shot, and flags a string with fewer shots than the stage calls for. On a stage with a time limit, in fast fire (a shot every few seconds) a pause of more than 20 seconds between shots, the magazine change, starts a new string; slow fire is always one string. Each string is timed first to last and judged against the limit on its own. A pinned or hovered shot shows the time "since last shot". The Performance table has a "First to last" column.
  - Import a **Garmin Xero** CSV for muzzle velocity. Shots are paired with ShotMarker shots by timing (falling back to velocity pattern), and you are asked when the shot counts or timing disagree.
  - Sessions with Garmin data but no ShotMarker string open a speed scatter plot (average and ±1 SD) in place of the target.
  - **Import sessions** takes every string in one ShotMarker export at once: each is listed with its distance, shots, score and time, and strings already saved are greyed out. Set the load, rifle and position once at the top and change any of them per string. Add Garmin's **.xlsx export** (one tab per session) and each tab is matched to its string by time, allowing for the two devices' clocks being set differently (a time zone, a few seconds of drift); the match can be changed per string, and each pairing says how its shots were lined up. A Garmin session left running across several strings goes to each of them, and each string takes only the Garmin shots in its own stretch of time (two strings can't take the same shot). One Import saves them all. A string split between loads (some shots saved from the session form) shows how many shots are saved and where, and imports only the rest. The single import in the session form still works as before; there, unticking a ShotMarker shot also unticks the Garmin shot paired with it, so splitting a string takes the right muzzle velocities.
  - **View file** opens a ShotMarker export and/or a Garmin CSV in the same viewer without saving anything, so a friend's string needs no placeholder load or rifle. Pick any string in the export; a Garmin file is paired with it the same way an import pairs them.
  - Any session in the viewer, saved or not, exports as an **Image** (PNG of the target as shown, with its numbers) or a **Report** (a printable page with the target, stats, load and a shot table; save it as a PDF from the print dialog). Both follow the ticked shots and the current zoom.
- **Matches** – score tracking by course of fire.
  - Pick a course and its stages are copied into the match (editing a course later doesn't change the scores or shot counts of matches already entered, but a changed time limit does carry to them, matched by stage name and distance). Enter a score and an X count per stage by hand, or link a Performance session to the stage to fill them from its ShotMarker score. Scores read like ShotMarker's, for example `95-3X`.
  - The arrow on each match in the list expands its stages: score, string times against the limit, and a button that opens a linked session's shots without going into the editor.
  - Linking sessions also fills in the match date and the rifle. "Link sessions by date" pairs sessions within a day of the match with stages by distance, and the session pickers list sessions near the match date first. A session belongs to at most one match.
  - **Records** view: personal bests per stage, course averages and trends. The stage section has course chips (the pick is remembered), and stages sort by distance and then firing order. A best that came from a saved session has a button that opens that session's shots.
- **Settings** – theme, units, label contents, courses of fire (add, edit, reorder stages; six Highpower and mid-range courses are seeded to start with), backup, and the running version.

The app is laid out for tablets and phones as well as desktop: on a tablet or computer, a table wider than the screen keeps its first column and its row buttons in place while the middle slides; on a phone, the Loads, Firearms and Performance tables (and Matches) become cards, with a sort picker, and the tab bar shrinks to icons. Column pickers (per table, separate for wide and narrow screens), inventory filter chips, the Records course chip, and the current tab (kept in the URL hash) are remembered by the browser or the database.

## Project structure

```
reloading-app/
├── app.py                         # Flask backend + REST API + label rendering
├── sm_decode.py                   # ShotMarker export decoder (tar → shots, scores, timestamps)
├── requirements.txt               # flask, gunicorn, reportlab
├── LICENSE                        # GNU GPL v3
├── DEPLOYING.md                   # How this repo's releases reach the server
├── docs/USER_MANUAL.md            # How to use the app, task by task (also the in-app Help page)
├── docs/images/                   # Its screenshots, from tools/screenshots.js (made-up demo data)
├── tools/screenshots.js           # Retakes those screenshots (needs Playwright)
├── Dockerfile                     # python:3.12-slim image; APP_VERSION build arg
├── docker-compose.yml             # Full stack: app + Cloudflare Tunnel (built from source)
├── docker-compose.portainer.yml   # App only, pulls a pinned image from GHCR (used by Portainer)
├── static/
│   ├── index.html                 # The whole front end
│   └── faces.js                   # Target-face ring tables, the one copy: the page loads it, and app.py reads it to re-score shots
├── tests/
│   ├── test_backend.py            # API and decoder checks, no packages needed (Flask is stubbed)
│   ├── frontend.test.js           # Pure-function checks lifted out of index.html, Node only
│   └── fixtures/                  # Real ShotMarker export and Garmin CSV used by the tests
└── .github/workflows/
    ├── ci.yml                     # Tests on pushes to main that touch code
    ├── release.yml                # Tag push: tests, tarball release, image to GHCR, deploy pin
    └── prune-images.yml           # Monthly: keep the newest 10 image versions in GHCR
```

## Run locally

Python 3.10+ (the image uses 3.12).

```bash
pip install -r requirements.txt
python app.py            # creates reloading.db in the current directory
```

Open http://localhost:5000. Set `DB_PATH=/path/to/mydata.db` to keep the database elsewhere.

## Tests

```bash
python3 tests/test_backend.py
node tests/frontend.test.js
```

Neither needs any packages. GitHub Actions runs both on pushes to `main` that change code (docs-only pushes cost nothing) and again on every release tag before anything is published.

## Run with Docker

```bash
docker compose up -d --build     # app + Cloudflare Tunnel (needs TUNNEL_TOKEN, see .env.example)
```

This stack has no login of its own. In the Cloudflare dashboard, point the tunnel's public hostname at
`http://reloading-app:5000`, and put Cloudflare Access or similar in front of it. Without a tunnel, drop the
`cloudflared` service and add a `ports:` mapping (for example `"5000:5000"`) to the app.

The database lives in a Docker volume (`reloading-data`), so rebuilding or redeploying keeps it.
**Never run `docker compose down -v`**: `-v` deletes the volume and every record in it.

How this repository's own releases are built and deployed (version tags, GHCR images, Portainer) is
described in [DEPLOYING.md](DEPLOYING.md).

## Backup & restore

**Online backup:** `GET /api/backup` returns a consistent copy of the SQLite database, even while the app is
running. The endpoint has no authentication, so keep it on your LAN and never expose it through a public tunnel.

```bash
curl -o reloading_backup.db http://<docker-host>:<port>/api/backup
```

A nightly scheduled pull of that URL is an easy automated backup. The database is small: roughly 3 KB per
22-shot session.

**Restore** by stopping the app, then copying the file over the volume's `reloading.db`:

```bash
docker run --rm -v reloading-data:/data -v "$(pwd)":/backup alpine cp /backup/reloading_backup.db /data/reloading.db
```

The Export CSV button in the app gives a portable text copy of the loads table only.

## Security

There is no login. Keep the app on your LAN or behind something that authenticates (Cloudflare Access,
Tailscale). All data from the database is HTML-escaped before display.

## REST API

All endpoints return JSON unless noted.

| Area        | Endpoints |
|-------------|-----------|
| Loads       | `GET/POST /api/loads`, `PUT/DELETE /api/loads/{id}`, `GET /api/loads/new-lot`, `GET /api/loads/{id}/label` (PDF) |
| Inventory   | `GET/POST /api/inventory`, `PUT/DELETE /api/inventory/{id}`, `POST /api/inventory/{id}/add`, `POST /api/inventory/check`, `GET /api/inventory/names/{category}` |
| Firearms    | `GET/POST /api/firearms`, `PUT/DELETE /api/firearms/{id}`, `GET /api/firearms/{id}/rounds` (breakdown and log), `POST /api/firearms/{id}/log`, `DELETE /api/round-log/{id}` |
| Performance | `GET/POST /api/performance`, `PUT/DELETE /api/performance/{id}` |
| ShotMarker  | `POST /api/shotmarker/upload` (parse only), `GET/POST/DELETE /api/performance/{id}/shots` |
| Chronograph | `POST /api/chrono/upload` (parse only), `GET/POST/DELETE /api/performance/{id}/chrono` |
| Courses     | `GET/POST /api/courses`, `PUT/DELETE /api/courses/{id}` (a course is a name plus a list of stages) |
| Matches     | `GET/POST /api/matches`, `PUT/DELETE /api/matches/{id}` (each match carries its stages, with scores and linked session ids) |
| Other       | `GET /api/stats`, `GET /api/distinct/{column}`, `GET/POST /api/settings`, `GET /api/version`, `GET /api/backup`, `GET /api/export`, `POST /api/import` |

`GET /api/loads` accepts `search`, `cartridge`, `powder_type`, `bullet_weight`, `annealed`, `sort` and `dir` (`ASC`/`DESC`).

```bash
curl "http://localhost:5000/api/loads?cartridge=308&sort=powder_weight&dir=ASC"
```

## License

Licensed under the [GNU General Public License v3.0](LICENSE). You may use, change and share this software;
if you share a changed version, you must share its source under the same license.
