from flask import Flask, jsonify, request, send_from_directory, Response
import sqlite3, os, csv, io, json, datetime, random, string, secrets, tempfile, re
from reportlab.lib import colors
from reportlab.lib.pagesizes import inch
from reportlab.pdfgen import canvas as rl_canvas
from sm_decode import decode_tar, compute_stats, mm_to_angular

app = Flask(__name__, static_folder="static")
DB_PATH = os.environ.get("DB_PATH", "reloading.db")

# Trust proxy headers from nginx
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

LOAD_COLUMNS = [
    "lot_number","date","cartridge","bullet_manufacturer","bullet_type",
    "bullet_weight","case_type","number_of_loads","rounds_made",
    "powder_type","powder_weight","cartridge_length","brass_length",
    "annealed","primer","base_to_ogive",
    # Factory ammo is a load too ("kind" = "factory"; empty for a handload): maker, product, the lot printed on the
    # box and the box's price. rounds_made is the rounds in a box.
    "kind","maker","product","box_lot","box_price"
]

# Highpower courses of fire (stage = name, distance, shots; 10 points a shot, X counted separately).
# These only seed an empty courses table; edit them in Settings.
def _stage(name, dist, shots, limit=None):
    st = {"name": name, "distance": dist, "distance_unit": "yd", "shots": shots}
    if limit:
        st["time_limit"] = limit          # seconds allowed for the stage
    return st

_SFS, _RFSIT, _RFP, _SFP = "Slow Fire Standing", "Rapid Fire Sitting", "Rapid Fire Prone", "Slow Fire Prone"
DEFAULT_COURSES = [
    ("Highpower Rifle Standard Course", [_stage(_SFS, 200, 20), _stage(_RFSIT, 200, 20, 60), _stage(_RFP, 300, 20, 70), _stage(_SFP, 600, 20)]),
    ("Highpower Rifle Long Course",     [_stage(_SFS, 200, 20), _stage(_RFSIT, 200, 20, 60), _stage(_RFP, 300, 20, 70), _stage(_SFP, 600, 40)]),
    ("National Match Course",           [_stage(_SFS, 200, 10), _stage(_RFSIT, 200, 10, 60), _stage(_RFP, 300, 10, 70), _stage(_SFP, 600, 20)]),
    ("President's Rifle Course",        [_stage(_SFS, 200, 10), _stage(_RFP, 300, 10, 70), _stage(_SFP, 600, 10)]),
    ("Mid-Range 300/500/600 Match",     [_stage(_SFP, 300, 20), _stage(_SFP, 500, 20), _stage(_SFP, 600, 20)]),
    ("Mid-Range 3x600 Match",           [_stage(_SFP, 600, 20), _stage(_SFP, 600, 20), _stage(_SFP, 600, 20)]),
]

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS loads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lot_number TEXT UNIQUE,
            date TEXT, cartridge TEXT,
            bullet_manufacturer TEXT, bullet_type TEXT, bullet_weight REAL,
            case_type TEXT, number_of_loads INTEGER, rounds_made INTEGER,
            powder_type TEXT, powder_weight REAL,
            cartridge_length REAL, brass_length REAL,
            annealed TEXT, primer TEXT, base_to_ogive REAL
        );
        CREATE TABLE IF NOT EXISTS inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            name TEXT NOT NULL,
            brand TEXT,
            quantity REAL NOT NULL DEFAULT 0,
            unit TEXT NOT NULL,
            caliber TEXT,
            weight_grains REAL,
            notes TEXT
        );
        CREATE TABLE IF NOT EXISTS firearms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            caliber TEXT,
            manufacturer TEXT,
            barrel_length REAL,
            barrel_length_unit TEXT DEFAULT 'in',
            twist_rate TEXT,
            notes TEXT
        );
        CREATE TABLE IF NOT EXISTS performance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lot_number TEXT NOT NULL,
            firearm_id INTEGER,
            date TEXT,
            distance REAL,
            distance_unit TEXT DEFAULT 'yd',
            avg_velocity REAL,
            std_dev REAL,
            extreme_spread REAL,
            group_size REAL,
            group_x REAL,
            group_y REAL,
            group_unit TEXT DEFAULT 'MOA',
            num_shots INTEGER,
            notes TEXT,
            FOREIGN KEY(firearm_id) REFERENCES firearms(id)
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        CREATE TABLE IF NOT EXISTS shotmarker_shots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            performance_id INTEGER NOT NULL,
            idx INTEGER,
            label TEXT,
            score TEXT,
            sighter INTEGER DEFAULT 0,
            x_mm REAL, y_mm REAL,
            x_moa REAL, y_moa REAL,
            v_fps REAL, temp_c REAL, ts INTEGER,
            face_id TEXT, distance REAL, dist_unit TEXT, bullet_d_mm REAL,
            FOREIGN KEY(performance_id) REFERENCES performance(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS chrono_shots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            performance_id INTEGER NOT NULL,
            idx INTEGER,
            speed_fps REAL,
            time TEXT,
            clean_bore INTEGER DEFAULT 0,
            cold_bore INTEGER DEFAULT 0,
            notes TEXT,
            ke REAL, power_factor REAL,
            sm_idx INTEGER,
            FOREIGN KEY(performance_id) REFERENCES performance(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS paper_photos (
            performance_id INTEGER PRIMARY KEY,
            jpeg BLOB NOT NULL,
            px_per_mm REAL, cx REAL, cy REAL, w INTEGER, h INTEGER,
            FOREIGN KEY(performance_id) REFERENCES performance(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            stages TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            date TEXT,
            location TEXT,
            entry_type TEXT,
            course_id INTEGER,
            course_name TEXT,
            firearm_id INTEGER,
            notes TEXT,
            FOREIGN KEY(firearm_id) REFERENCES firearms(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS match_stages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id INTEGER NOT NULL,
            idx INTEGER,
            name TEXT NOT NULL,
            distance REAL,
            distance_unit TEXT DEFAULT 'yd',
            shots INTEGER NOT NULL,
            score INTEGER,
            x_count INTEGER,
            performance_id INTEGER,
            FOREIGN KEY(match_id) REFERENCES matches(id) ON DELETE CASCADE,
            FOREIGN KEY(performance_id) REFERENCES performance(id) ON DELETE SET NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_match_stage_session
            ON match_stages(performance_id) WHERE performance_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS round_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firearm_id INTEGER NOT NULL,
            date TEXT,
            rounds INTEGER NOT NULL,
            note TEXT,
            FOREIGN KEY(firearm_id) REFERENCES firearms(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS lands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firearm_id INTEGER NOT NULL,
            bullet_manufacturer TEXT, bullet_type TEXT NOT NULL, bullet_weight REAL,
            touch_cbto REAL, touch_coal REAL,
            FOREIGN KEY(firearm_id) REFERENCES firearms(id) ON DELETE CASCADE
        );
    """)
    # Courses of fire: seeded once, then yours to edit in Settings
    if not conn.execute("SELECT 1 FROM courses LIMIT 1").fetchone():
        for cname, stages in DEFAULT_COURSES:
            conn.execute("INSERT INTO courses(name, stages) VALUES(?,?)", (cname, json.dumps(stages)))
    # Default settings
    defaults = {
        "label_width_mm": "50",
        "label_height_mm": "30",
        "label_units": "mm",
        "label_name": "",
        # Per-field label toggles
        "label_show_cartridge":           "1",
        "label_show_lot_number":          "1",
        "label_show_bullet_manufacturer": "1",
        "label_show_bullet_type":         "1",
        "label_show_bullet_weight":       "1",
        "label_show_powder_type":         "1",
        "label_show_powder_weight":       "1",
        "label_show_cartridge_length":    "1",
        "label_show_primer":              "1",
        "label_show_date":                "1",
        "label_show_case_type":           "1",
        "label_show_annealed":            "1",
        "label_show_number_of_loads":     "1",
        "label_show_rounds_made":         "0",
        "auto_decrement": "1",
        # Which components count toward a load's cost per round. Brass is off: it is reused, so its price
        # isn't really spent on one round.
        "cost_bullets": "1", "cost_primers": "1", "cost_powder": "1", "cost_brass": "0",
    }
    for k, v in defaults.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))

    # ── Migrations: safely add columns that may not exist yet ──
    migrations = [
        ("loads",    "rounds_made",    "INTEGER"),
        ("performance", "group_x",     "REAL"),
        ("performance", "group_y",     "REAL"),
        ("loads",    "lot_number",     "TEXT"),
        ("loads",    "base_to_ogive",  "REAL"),
        ("firearms", "manufacturer",   "TEXT"),
        ("firearms", "barrel_length_unit", "TEXT DEFAULT 'in'"),
        ("firearms", "start_rounds",       "INTEGER DEFAULT 0"),
        ("firearms", "life_rounds",        "INTEGER"),
        ("performance", "position",        "TEXT"),
        ("performance", "muzzle_avg_velocity",    "REAL"),
        ("performance", "muzzle_std_dev",         "REAL"),
        ("performance", "muzzle_extreme_spread",  "REAL"),
        ("performance", "score_text",             "TEXT"),
        ("performance", "score_total",            "INTEGER"),
        ("performance", "use_score",              "INTEGER DEFAULT 1"),
        ("performance", "orig_face",              "TEXT"),
        ("performance", "rescore_text",           "TEXT"),
        ("performance", "rescore_total",          "INTEGER"),
        ("performance", "rescore_face",           "TEXT"),
        ("shotmarker_shots", "rescore",           "TEXT"),
        ("match_stages", "time_limit",            "INTEGER"),
        ("inventory", "avg_cost",                 "REAL"),
        ("loads", "cost_per_round",               "REAL"),
        ("loads", "cost_missing",                 "TEXT"),
        ("loads", "kind",                         "TEXT"),
        ("loads", "maker",                        "TEXT"),
        ("loads", "product",                      "TEXT"),
        ("loads", "box_lot",                      "TEXT"),
        ("loads", "box_price",                    "REAL"),
    ]
    for table, col, coldef in migrations:
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {coldef}")
        except Exception:
            pass  # column already exists

    # Sessions saved before the score column existed get theirs worked out from their saved shots
    for r in conn.execute(
        "SELECT DISTINCT s.performance_id FROM shotmarker_shots s "
        "JOIN performance p ON p.id = s.performance_id WHERE p.score_text IS NULL"
    ).fetchall():
        _store_score(conn, r["performance_id"])

    # Remember the face each session was scored on. One whose score was already switched off had its face changed
    # (or its distance) after import, so its original face is unknown ("?") and it is re-scored on the current one.
    for r in conn.execute(
        "SELECT DISTINCT p.id, p.use_score FROM performance p JOIN shotmarker_shots s ON s.performance_id = p.id "
        "WHERE p.orig_face IS NULL"
    ).fetchall():
        face = conn.execute("SELECT face_id FROM shotmarker_shots WHERE performance_id=? LIMIT 1", (r["id"],)).fetchone()["face_id"]
        if r["use_score"] == 0:
            conn.execute("UPDATE performance SET orig_face='?' WHERE id=?", (r["id"],))
            _apply_rescore(conn, r["id"])
        else:
            conn.execute("UPDATE performance SET orig_face=? WHERE id=?", (face, r["id"]))

    # One-time: the usual rapid-fire limits (sitting 60 s, prone 70 s) for courses and match stages that predate them.
    # Edit or clear them afterwards in Settings; this does not run again.
    if not conn.execute("SELECT 1 FROM settings WHERE key='rapid_times_seeded'").fetchone():
        limits = {"Rapid Fire Sitting": 60, "Rapid Fire Prone": 70}
        for r in conn.execute("SELECT id, stages FROM courses").fetchall():
            stages, changed = json.loads(r["stages"] or "[]"), False
            for st in stages:
                lim = limits.get(st.get("name"))
                if lim and not st.get("time_limit"):
                    st["time_limit"] = lim
                    changed = True
            if changed:
                conn.execute("UPDATE courses SET stages=? WHERE id=?", (json.dumps(stages), r["id"]))
        for name, lim in limits.items():
            conn.execute("UPDATE match_stages SET time_limit=? WHERE name=? AND time_limit IS NULL", (lim, name))
        conn.execute("INSERT INTO settings(key, value) VALUES('rapid_times_seeded', '1')")

    conn.commit()
    conn.close()

# ── Score ─────────────────────────────────────────────────────
def compute_score(shots, face_id=""):
    """Total and special-ring count of the record shots, in ShotMarker's own '191-5X' style.
    What an X or V counts is the face's own definition in the device software (the `score` of each face in
    static/faces.js: 10 on NRA/ISSF faces, 6 for the X on the ICFRA 'IFX' faces, 5 for the V on the 'IF'/'IS' faces),
    checked against all 58 faces. Faces not in that table fall back to the same values by face name.
    Returns (total, text) or (None, None)."""
    total = count = n = 0
    kind = "X"
    for s in shots:
        if s.get("sighter"): continue
        sc = str(s.get("score") or "").strip().upper()
        if sc in ("X", "V"):
            total += _special_value(face_id, sc); count += 1; n += 1; kind = sc
        elif sc.isdigit(): total += int(sc); n += 1
    if not n:
        return None, None
    # A face with no X or V ring (ISSF C200, Target Rifle D/F) shows just the total, as the device does
    fd = get_face(face_id)
    if fd and len(fd.get("score") or []) < 2:
        return total, str(total)
    return total, f"{total}-{count}{kind}"

def _special_value(face_id, marker):
    """Points for an X (or V) hit: the face's own value from faces.js, or the usual one if the face isn't listed."""
    sc = (get_face(face_id) or {}).get("score") or []
    if len(sc) > 1 and str(sc[1]).upper() == marker and isinstance(sc[0], (int, float)):
        return int(sc[0])
    if marker == "V":
        return 5
    return 6 if str(face_id or "").startswith("IFX") else 10

def _store_score(conn, pid):
    rows = [dict(r) for r in conn.execute(
        "SELECT score, sighter, face_id FROM shotmarker_shots WHERE performance_id=? ORDER BY idx", (pid,)).fetchall()]
    total, text = compute_score(rows, rows[0]["face_id"] if rows else "")
    conn.execute("UPDATE performance SET score_total=?, score_text=? WHERE id=?", (total, text, pid))

# ── Re-scoring on another target face ────────────────────────
# ShotMarker scores each shot on the face it was shot at. If you change the face afterwards, the shots are scored
# again here from their saved positions and kept apart (shotmarker_shots.rescore, performance.rescore_*) so the
# device's own scores are never overwritten. The rule is a copy of calc_shot_score in the ShotMarker software
# (version 122d): a shot takes the first ring, working outwards, for which centre distance < ring radius + bullet
# radius; outside every ring it scores the board's value (0 on most faces, 1 on the F-Class and TR faces); off the
# board it scores 0. On the real strings in tests/fixtures it reproduces the device's scores exactly.
try:
    _HERE = os.path.dirname(os.path.abspath(__file__))
except NameError:                      # exec'd without a file (the tests set __file__, this is only a fallback)
    _HERE = os.getcwd()
try:
    # static/faces.js is the one copy of the ring tables: the page loads it as a script, and it is strict JSON
    # after the "const SM_FACES=" prefix, so the same file serves both
    with open(os.path.join(_HERE, "static", "faces.js"), encoding="utf-8") as _f:
        _txt = _f.read()
    FACES = json.loads(_txt[_txt.index("{", _txt.index("SM_FACES")):_txt.rindex("}") + 1])
except (OSError, ValueError):
    FACES = {}

def get_face(face_id):
    """A face from faces.js, or one scaled from it for a target printed at another distance: "NRA_SR@0.5" is SR at
    half size, "NRA_SR@0.5r0.308" the same with its rings reduced for a 0.308 in bullet the way NRA reduced targets
    are (see target_layout). None for an unknown face."""
    f = FACES.get(face_id)
    if f or not face_id or "@" not in face_id:
        return f
    base, _, rest = face_id.partition("@")
    b, m = FACES.get(base), re.fullmatch(r"([0-9.]+)(?:r([0-9.]+))?", rest)
    if not b or not m or b.get("polys"):
        return None
    try:
        sc, cal = float(m.group(1)), float(m.group(2) or 0)
    except ValueError:
        return None
    sh = (1 - sc) * cal * 25.4 / 2 if cal and sc < 1 else 0.0
    rings = [{**r, "r": round(r["r"] * sc - sh, 3)} for r in b["rings"] if r["r"] * sc - sh > 0]
    board = b.get("board") or {}
    board = {**board, "w": (board.get("w") or 0) * sc, "h": (board.get("h") or 0) * sc} if board else board
    return {**b, "name": f"{b['name']} x{sc:g}" + (" reduced" if sh else ""), "rings": rings, "board": board}

def ring_score(x_mm, y_mm, bullet_d_mm, face):
    """'X', 'V', or the ring value as text; '0' for a miss. None when the position isn't known.
    `face` is an entry of FACES (rings, board). Positions are measured from the centre of the target."""
    if x_mm is None or y_mm is None:
        return None
    half = (bullet_d_mm or 7.82) / 2.0                 # the device assumes 7.82 mm when a shot has no bullet size
    board = face.get("board") or {}
    w, h = board.get("w"), board.get("h")
    if w and h and (abs(x_mm) > w / 2.0 + half or abs(y_mm) > h / 2.0 + half):
        return "0"                                     # off the board altogether
    dist = (x_mm ** 2 + y_mm ** 2) ** 0.5
    polys = face.get("polys") or []
    # The device checks, in this order: shapes marked "top", the rings, the other shapes, then the board
    for p in polys:
        if p.get("top") and _hits_poly(x_mm, y_mm, half + (p.get("line") or 0) / 2.0, p["pts"]):
            return str(p["score"])
    for ring in sorted(face["rings"], key=lambda r: r["r"]):
        if dist < ring["r"] + half:
            return str(ring["score"])
    for p in polys:
        if not p.get("top") and _hits_poly(x_mm, y_mm, half + (p.get("line") or 0) / 2.0, p["pts"]):
            return str(p["score"])
    return str(board.get("score") or 0)                # on the board, outside every ring

def _hits_poly(x, y, radius, pts):
    """The bullet (a circle of `radius` at x, y) touches a shape: its centre is inside, or closer than `radius` to an
    edge. Same test as circleIntersectsPolygon in the device software (edges include the one closing the shape)."""
    inside, n = False, len(pts)
    j = n - 1
    for i in range(n):
        cx, cy = pts[i]
        fx, fy = pts[j]
        if (y < cy) != (y < fy) and x < (fx - cx) * (y - cy) / (fy - cy) + cx:
            inside = not inside
        j = i
    if inside:
        return True
    for i in range(n):
        ax, ay = pts[i - 1]                            # i = 0 pairs the last point with the first
        bx, by = pts[i]
        dx, dy = bx - ax, by - ay
        seg = dx * dx + dy * dy
        t = 0.0 if not seg else ((x - ax) * dx + (y - ay) * dy) / seg
        t = 0.0 if t < 0 else 1.0 if t > 1 else t
        if ((x - (ax + t * dx)) ** 2 + (y - (ay + t * dy)) ** 2) ** 0.5 < radius:
            return True
    return False

def _clear_rescore(conn, pid):
    conn.execute("UPDATE shotmarker_shots SET rescore=NULL WHERE performance_id=?", (pid,))
    conn.execute("UPDATE performance SET rescore_text=NULL, rescore_total=NULL, rescore_face=NULL WHERE id=?", (pid,))

def _apply_rescore(conn, pid):
    """Re-score a session's saved shots on the face they are on now, unless that is the face they were imported on."""
    shots = conn.execute(
        "SELECT id, x_mm, y_mm, bullet_d_mm, sighter, face_id FROM shotmarker_shots WHERE performance_id=? ORDER BY idx",
        (pid,)).fetchall()
    if not shots:
        return
    face = shots[0]["face_id"]
    orig = conn.execute("SELECT orig_face FROM performance WHERE id=?", (pid,)).fetchone()["orig_face"]
    face_def = get_face(face)
    # Unknown faces, and any flagged rescore:false (scored with polygons, which rings can't describe; no face in
    # faces.js is), can't be re-scored from rings
    if not face_def or face_def.get("rescore") is False or (orig and orig == face):
        _clear_rescore(conn, pid)
        return
    scored = []
    for sh in shots:
        sc = ring_score(sh["x_mm"], sh["y_mm"], sh["bullet_d_mm"], face_def)
        conn.execute("UPDATE shotmarker_shots SET rescore=? WHERE id=?", (sc, sh["id"]))
        scored.append({"score": sc, "sighter": sh["sighter"]})
    total, text = compute_score(scored, face)
    conn.execute("UPDATE performance SET rescore_text=?, rescore_total=?, rescore_face=? WHERE id=?", (text, total, face, pid))

def get_settings():
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}

# ── Lot number generation ─────────────────────────────────────
def generate_lot_number(conn):
    today = datetime.date.today().strftime("%Y%m%d")
    rows = conn.execute(
        "SELECT lot_number FROM loads WHERE lot_number LIKE ? ORDER BY lot_number DESC",
        (f"{today}-%",)
    ).fetchall()
    if not rows:
        return f"{today}-001"
    last = rows[0]["lot_number"]
    try:
        seq = int(last.split("-")[1]) + 1
    except (IndexError, ValueError):
        seq = len(rows) + 1
    return f"{today}-{seq:03d}"

def generate_factory_lot(conn):
    """F-0001, F-0002, ...: factory ammo's own numbers, so they never clash with the dated handload lots."""
    n = 0
    for r in conn.execute("SELECT lot_number FROM loads WHERE lot_number LIKE 'F-%'").fetchall():
        try: n = max(n, int(r["lot_number"][2:]))
        except ValueError: pass
    return f"F-{n + 1:04d}"

def _factory_cost(data):
    """A factory load's cost per round: the box price over the rounds in the box."""
    price, n = _to_float(data.get("box_price")), _to_float(data.get("rounds_made"))
    return round(price / n, 4) if price > 0 and n > 0 else None

# ── Frontend ──────────────────────────────────────────────────
@app.route("/")
@app.route("/<path:page>")
def index(page=None):
    return send_from_directory("static", "index.html")

# The user manual (docs/USER_MANUAL.md, the same file GitHub shows) and its screenshots, for the Help page
DOCS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")

@app.route("/api/manual")
def user_manual():
    try:
        with open(os.path.join(DOCS_DIR, "USER_MANUAL.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return jsonify({"error": "The user manual isn't installed"}), 404
    return Response(text, mimetype="text/markdown")

@app.route("/docs/images/<path:name>")
def manual_image(name):
    return send_from_directory(os.path.join(DOCS_DIR, "images"), name)

# ── Loads ─────────────────────────────────────────────────────
@app.route("/api/loads")
def list_loads():
    search   = request.args.get("search","").strip()
    cart     = request.args.get("cartridge","").strip()
    powder   = request.args.get("powder_type","").strip()
    bwt      = request.args.get("bullet_weight","").strip()
    annealed = request.args.get("annealed","").strip()
    kind     = request.args.get("kind","").strip()
    sort_col = request.args.get("sort","id")
    sort_dir = request.args.get("dir","desc").upper()
    if sort_col not in ["id"]+LOAD_COLUMNS: sort_col="id"
    if sort_dir not in ("ASC","DESC"): sort_dir="DESC"
    where, params = [], []
    if search:
        clauses = " OR ".join(f"COALESCE({c},'') LIKE ?" for c in LOAD_COLUMNS)
        where.append(f"({clauses})"); params.extend([f"%{search}%"]*len(LOAD_COLUMNS))
    if cart:    where.append("cartridge LIKE ?");                    params.append(f"%{cart}%")
    if powder:  where.append("powder_type LIKE ?");                  params.append(f"%{powder}%")
    if bwt:     where.append("CAST(bullet_weight AS TEXT) LIKE ?");  params.append(f"%{bwt}%")
    if annealed:where.append("annealed = ?");                        params.append(annealed)
    if kind == "factory": where.append("kind = 'factory'")
    elif kind == "hand":  where.append("COALESCE(kind,'') <> 'factory'")
    sql = "SELECT * FROM loads"
    if where: sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {sort_col} {sort_dir}"
    conn = get_db()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/loads/new-lot")
def new_lot():
    conn = get_db()
    lot = generate_factory_lot(conn) if request.args.get("kind") == "factory" else generate_lot_number(conn)
    conn.close()
    return jsonify({"lot_number": lot})

@app.route("/api/loads", methods=["POST"])
def create_load():
    data = request.json or {}
    conn = get_db()
    factory = data.get("kind") == "factory"
    if not data.get("lot_number"):
        data["lot_number"] = generate_factory_lot(conn) if factory else generate_lot_number(conn)
    vals = {c: data.get(c) or None for c in LOAD_COLUMNS}
    # Cost per round is stamped now, at build time, so later purchases at other prices don't change it
    s = get_settings()
    if factory:
        vals["cost_per_round"], vals["cost_missing"] = _factory_cost(data), None
    else:
        vals["cost_per_round"], vals["cost_missing"] = _load_cost(conn, data, s)
    cols = list(vals.keys())
    try:
        cur = conn.execute(
            f"INSERT INTO loads ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})",
            list(vals.values())
        )
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": f"Lot number {vals['lot_number']} is already used by another load"}), 409
    conn.commit()

    # Auto-decrement inventory (factory ammo is only logged, nothing comes out of inventory)
    if s.get("auto_decrement","1") == "1" and not factory:
        rounds = int(_to_float(data.get("rounds_made")))   # "12.0" or "" must not fail after the load is saved
        if rounds > 0:
            _decrement_inventory(conn, data, rounds)
            conn.commit()

    row = conn.execute("SELECT * FROM loads WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201

@app.route("/api/loads/backfill-cost", methods=["POST"])
def backfill_load_costs():
    """Work out cost per round for loads that have none (built before cost tracking), from today's average costs
    and today's choice of components. A load that already has a cost is left alone, unless {"all": true} asks to
    recalculate every load (which replaces the costs stamped when they were built)."""
    redo = bool((request.json or {}).get("all"))
    conn = get_db()
    s = get_settings()
    rows = conn.execute("SELECT * FROM loads" + ("" if redo else " WHERE cost_per_round IS NULL")).fetchall()
    filled = partial = 0
    for r in rows:
        cost, missing = _load_cost(conn, dict(r), s)
        if cost is None:
            if redo:
                conn.execute("UPDATE loads SET cost_per_round=NULL, cost_missing=? WHERE id=?", (missing, r["id"]))
            continue
        conn.execute("UPDATE loads SET cost_per_round=?, cost_missing=? WHERE id=?", (cost, missing, r["id"]))
        filled += 1
        partial += 1 if missing else 0
    conn.commit()
    conn.close()
    return jsonify({"checked": len(rows), "filled": filled, "partial": partial, "left": len(rows) - filled})

@app.route("/api/loads/<int:lid>", methods=["PUT"])
def update_load(lid):
    data = request.json or {}
    vals = {c: data.get(c) or None for c in LOAD_COLUMNS}
    if data.get("kind") == "factory":           # a changed box price or count changes its cost per round
        vals["cost_per_round"], vals["cost_missing"] = _factory_cost(data), None
    sets = ", ".join(f"{c}=?" for c in vals)
    conn = get_db()
    try:
        conn.execute(f"UPDATE loads SET {sets} WHERE id=?", [*vals.values(), lid])
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": f"Lot number {vals['lot_number']} is already used by another load"}), 409
    conn.commit()
    row = conn.execute("SELECT * FROM loads WHERE id=?", (lid,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route("/api/loads/<int:lid>", methods=["DELETE"])
def delete_load(lid):
    conn = get_db()
    conn.execute("DELETE FROM loads WHERE id=?", (lid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

GRAINS_PER_UNIT = {"lb": 7000.0, "oz": 437.5, "g": 15.4324}

def _to_float(v):
    try: return float(v)
    except (TypeError, ValueError): return 0.0

def _inv_find(conn, category, names):
    """The inventory row named by the first of `names` that matches one (case doesn't matter), or None."""
    for n in names:
        if not n: continue
        row = conn.execute(
            "SELECT * FROM inventory WHERE category=? AND LOWER(name)=LOWER(?)",
            (category, n)).fetchone()
        if row: return row
    return None

def _inv_find_bullet(conn, rec):
    """The inventory bullet a load's bullet is: same name, and maker and weight agree where both are given (see
    _same_bullet), so an 80 gr Match King is not taken for a 77 gr one. None if there is none, or if the load gives
    no weight and inventory holds the bullet in more than one."""
    rows = [r for r in conn.execute("SELECT * FROM inventory WHERE category='Bullets' ORDER BY id")
            if _same_bullet(rec, _inv_bullet(r))]
    weights = {r["weight_grains"] for r in rows}
    if len(rows) > 1 and not _to_float(rec.get("bullet_weight")) and len(weights) > 1:
        return None
    return rows[0] if rows else None

def _bullet_names(rec):
    """The names a bullet goes by, as a load's bullet is looked up in inventory: "maker type", then "type"."""
    maker = str(rec.get("bullet_manufacturer") or "").strip()
    btype = str(rec.get("bullet_type") or "").strip()
    return [n for n in (f"{maker} {btype}".strip(), btype) if n]

def _load_components(conn, data, rounds):
    """Resolve each component of a load to its inventory row and the amount
    this load consumes, in that row's own unit (row is None if not in inventory)."""
    def s(key): return str(data.get(key) or "").strip()
    def find(category, names): return _inv_find(conn, category, names)

    comps = []
    if s("bullet_type"):
        names = [f"{s('bullet_manufacturer')} {s('bullet_type')}".strip(), s("bullet_type")]
        comps.append(("Bullets", s("bullet_type"), s("bullet_manufacturer"), names, float(rounds)))
    if s("primer"):
        comps.append(("Primers", s("primer"), "", [s("primer")], float(rounds)))
    if s("case_type"):
        comps.append(("Brass/Cases", s("case_type"), "", [s("case_type")], float(rounds)))
    if s("powder_type"):
        comps.append(("Powder", s("powder_type"), "", [s("powder_type")], None))

    out = []
    for category, name, brand, names, needed in comps:
        row = _inv_find_bullet(conn, data) if category == "Bullets" else find(category, names)
        if category == "Powder":
            grains = _to_float(data.get("powder_weight")) * rounds
            # powder_weight is grains per round; convert to the item's unit (lb if unknown)
            needed = grains / GRAINS_PER_UNIT.get(row["unit"] if row else "lb", 7000.0) if grains else None
        out.append({"category": category, "name": name, "brand": brand, "row": row, "needed": needed})
    return out

def _decrement_inventory(conn, data, rounds):
    """Decrement inventory based on a load record."""
    for c in _load_components(conn, data, rounds):
        if c["row"] and c["needed"] and c["needed"] > 0:
            conn.execute(
                "UPDATE inventory SET quantity = MAX(0, quantity - ?) WHERE id=?",
                (c["needed"], c["row"]["id"]))

# ── Inventory ─────────────────────────────────────────────────
@app.route("/api/inventory")
def list_inventory():
    cat = request.args.get("category","")
    conn = get_db()
    if cat:
        rows = conn.execute("SELECT * FROM inventory WHERE category=? ORDER BY category,name", (cat,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM inventory ORDER BY category,name").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/inventory", methods=["POST"])
def create_inventory():
    data = request.json or {}
    cols = ["category","name","brand","quantity","unit","caliber","weight_grains","notes"]
    vals = {c: data.get(c) or None for c in cols}
    if not vals["category"] or not vals["name"]:
        return jsonify({"error":"category and name required"}), 400
    if vals["quantity"] is None: vals["quantity"] = 0
    cost, err = _cost_value(data)
    if err: return jsonify({"error": err}), 400
    vals["avg_cost"] = cost
    cols = list(vals)
    conn = get_db()
    cur = conn.execute(
        f"INSERT INTO inventory ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})",
        list(vals.values())
    )
    conn.commit()
    row = conn.execute("SELECT * FROM inventory WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201

@app.route("/api/inventory/<int:iid>", methods=["PUT"])
def update_inventory(iid):
    data = request.json or {}
    cols = ["category","name","brand","quantity","unit","caliber","weight_grains","notes"]
    vals = {c: data.get(c) for c in cols}
    if "avg_cost" in data:                  # left as it is unless the form sends it
        cost, err = _cost_value(data)
        if err: return jsonify({"error": err}), 400
        vals["avg_cost"] = cost
    sets = ", ".join(f"{c}=?" for c in vals)
    conn = get_db()
    conn.execute(f"UPDATE inventory SET {sets} WHERE id=?", [*vals.values(), iid])
    conn.commit()
    row = conn.execute("SELECT * FROM inventory WHERE id=?", (iid,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route("/api/inventory/<int:iid>", methods=["DELETE"])
def delete_inventory(iid):
    conn = get_db()
    conn.execute("DELETE FROM inventory WHERE id=?", (iid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/inventory/<int:iid>/add", methods=["POST"])
def add_inventory_stock(iid):
    """Add to an item's quantity, leaving every other field as it is. With `price` (what was paid for this amount)
    the item's cost per unit becomes the weighted average of the stock on hand and this purchase."""
    data = request.json or {}
    amount = _to_float(data.get("amount"))
    if amount <= 0:
        return jsonify({"error": "amount must be greater than 0"}), 400
    price = data.get("price")
    price = None if price in (None, "") else _to_float(price)
    if price is not None and price < 0:
        return jsonify({"error": "price can't be negative"}), 400
    conn = get_db()
    old = conn.execute("SELECT quantity, avg_cost FROM inventory WHERE id=?", (iid,)).fetchone()
    if not old:
        conn.close()
        return jsonify({"error": "Not found"}), 404
    conn.execute("UPDATE inventory SET quantity = ROUND(quantity + ?, 4) WHERE id=?", (amount, iid))
    if price is not None:
        conn.execute("UPDATE inventory SET avg_cost=? WHERE id=?",
                     (_weighted_cost(old["quantity"], old["avg_cost"], amount, price), iid))
    conn.commit()
    row = conn.execute("SELECT * FROM inventory WHERE id=?", (iid,)).fetchone()
    conn.close()
    return jsonify(dict(row))

def _cost_value(data):
    """avg_cost from a request: a cost per unit of 0 or more, or blank. Returns (value, error)."""
    v = data.get("avg_cost")
    if v in (None, ""): return None, None
    try: v = float(v)
    except (TypeError, ValueError): return None, "cost must be a number"
    return (v, None) if v >= 0 else (None, "cost can't be negative")

def _weighted_cost(qty, avg, amount, price):
    """Cost per unit after buying `amount` for `price`: the average over the stock on hand and the new stock.
    Stock on hand with no known cost (or none left) counts at the new price."""
    qty = max(qty or 0, 0)
    if avg is None or qty == 0:
        return price / amount
    return (qty * avg + price) / (qty + amount)

COST_SETTINGS = {"Bullets": "cost_bullets", "Primers": "cost_primers", "Powder": "cost_powder", "Brass/Cases": "cost_brass"}

def _load_cost(conn, data, settings):
    """Cost of one round of a load from its components' current average costs, counting only the component types
    chosen in Settings. Returns (cost, missing): missing names the counted components with no cost (not in
    inventory, or no cost entered); the cost covers the rest. Cost is None when nothing could be costed."""
    total, priced, missing = 0.0, False, []
    for c in _load_components(conn, data, 1):
        if settings.get(COST_SETTINGS[c["category"]], "0") != "1":
            continue
        row = c["row"]
        if not row or row["avg_cost"] is None or not c["needed"]:
            missing.append(c["name"])
            continue
        total += row["avg_cost"] * c["needed"]
        priced = True
    return (round(total, 4) if priced else None), (", ".join(missing) or None)

@app.route("/api/inventory/check", methods=["POST"])
def check_inventory():
    """Report load components that are missing from inventory, or that this
    load would use more of than is in stock."""
    data = request.json or {}
    rounds = int(_to_float(data.get("rounds_made")))
    check_stock = rounds > 0 and get_settings().get("auto_decrement", "1") == "1"
    conn = get_db()
    issues = []
    for c in _load_components(conn, data, rounds):
        row = c["row"]
        if not row:
            issues.append({"status": "missing", "category": c["category"],
                           "name": c["name"], "brand": c["brand"]})
        elif check_stock and c["needed"] and (row["quantity"] or 0) < c["needed"]:
            available = row["quantity"] or 0
            issues.append({"status": "short", "category": c["category"],
                           "name": row["name"], "brand": row["brand"] or "",
                           "inventory_id": row["id"], "unit": row["unit"],
                           "available": round(available, 4),
                           "needed": round(c["needed"], 4),
                           "shortfall": round(c["needed"] - available, 4)})
    conn.close()
    return jsonify(issues)

# ── Firearms ──────────────────────────────────────────────────
@app.route("/api/firearms")
def list_firearms():
    conn = get_db()
    rows = conn.execute("SELECT * FROM firearms ORDER BY name").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["rounds_total"] = _firearm_rounds(conn, d["id"], d)["total"]
        out.append(d)
    conn.close()
    return jsonify(out)

FIREARM_COLS = ["name","caliber","manufacturer","barrel_length","barrel_length_unit","twist_rate","notes",
                "start_rounds","life_rounds"]

def _clean_round_counts(vals):
    """start_rounds / life_rounds are optional whole numbers. Returns an error message or None."""
    for key, label, minimum in (("start_rounds", "rounds before tracking", 0), ("life_rounds", "expected barrel life", 1)):
        v = vals.get(key)
        if v is None:
            continue
        n = _to_int(v)
        if n is None or n < minimum:
            return f"{label} must be a whole number of at least {minimum}"
        vals[key] = n
    return None

TWIST_RE = re.compile(r"^1:\d+(\.\d+)?$")

def _bad_twist(vals):
    """Twist rate is stored as '1:x'; the unit is the firearm's barrel length unit."""
    t = vals["twist_rate"]
    return t is not None and not TWIST_RE.match(str(t))

@app.route("/api/firearms", methods=["POST"])
def create_firearm():
    data = request.json or {}
    cols = FIREARM_COLS
    vals = {c: data.get(c) or None for c in cols}
    if _bad_twist(vals):
        return jsonify({"error": "twist_rate must look like 1:10"}), 400
    err = _clean_round_counts(vals)
    if err:
        return jsonify({"error": err}), 400
    conn = get_db()
    cur = conn.execute(
        f"INSERT INTO firearms ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})",
        list(vals.values())
    )
    conn.commit()
    row = conn.execute("SELECT * FROM firearms WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201

@app.route("/api/firearms/<int:fid>", methods=["PUT"])
def update_firearm(fid):
    data = request.json or {}
    cols = FIREARM_COLS
    vals = {c: data.get(c) or None for c in cols}
    if _bad_twist(vals):
        return jsonify({"error": "twist_rate must look like 1:10"}), 400
    err = _clean_round_counts(vals)
    if err:
        return jsonify({"error": err}), 400
    sets = ", ".join(f"{c}=?" for c in vals)
    conn = get_db()
    conn.execute(f"UPDATE firearms SET {sets} WHERE id=?", [*vals.values(), fid])
    conn.commit()
    row = conn.execute("SELECT * FROM firearms WHERE id=?", (fid,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route("/api/firearms/<int:fid>", methods=["DELETE"])
def delete_firearm(fid):
    conn = get_db()
    # Sessions keep their rifle (the link has no ON DELETE), so say why instead of failing on the constraint
    n = conn.execute("SELECT COUNT(*) FROM performance WHERE firearm_id=?", (fid,)).fetchone()[0]
    if n:
        conn.close()
        return jsonify({"error": f"{n} performance session{'s' if n != 1 else ''} use{'' if n != 1 else 's'} this firearm. "
                                 f"Move {'them' if n != 1 else 'it'} to another firearm or delete {'them' if n != 1 else 'it'} first."}), 409
    conn.execute("DELETE FROM firearms WHERE id=?", (fid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── Rounds fired ──────────────────────────────────────────────
# Each firearm entry is a barrel (fitting a new barrel means adding a new entry), so its round count is just:
# the rounds it had before the app (start_rounds) + its performance sessions (the most of the typed count, the
# saved ShotMarker shots including sighters, and the Garmin shots) + match stages with a score but no linked
# session (a linked one is already in its session) + the round log, for anything fired outside the app.
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

def _firearm_rounds(conn, fid, row=None):
    row = row or conn.execute("SELECT * FROM firearms WHERE id=?", (fid,)).fetchone()
    sessions = 0
    for r in conn.execute("""SELECT p.num_shots,
            (SELECT COUNT(*) FROM shotmarker_shots s WHERE s.performance_id = p.id) AS sm,
            (SELECT COUNT(*) FROM chrono_shots c WHERE c.performance_id = p.id) AS ch
        FROM performance p WHERE p.firearm_id=?""", (fid,)).fetchall():
        sessions += max(_to_int(r["num_shots"]) or 0, r["sm"], r["ch"])
    matches = conn.execute("""SELECT COALESCE(SUM(s.shots), 0) FROM match_stages s JOIN matches m ON m.id = s.match_id
        WHERE m.firearm_id=? AND s.performance_id IS NULL AND s.score IS NOT NULL""", (fid,)).fetchone()[0]
    logged = conn.execute("SELECT COALESCE(SUM(rounds), 0) FROM round_log WHERE firearm_id=?", (fid,)).fetchone()[0]
    start = (row["start_rounds"] if row else 0) or 0
    return {"start": start, "sessions": sessions, "matches": matches, "logged": logged,
            "total": start + sessions + matches + logged}

def _rounds_payload(conn, fid):
    row = conn.execute("SELECT * FROM firearms WHERE id=?", (fid,)).fetchone()
    info = _firearm_rounds(conn, fid, row)
    info["firearm_id"] = fid
    info["life_rounds"] = row["life_rounds"]
    info["log"] = [dict(r) for r in conn.execute(
        "SELECT * FROM round_log WHERE firearm_id=? ORDER BY date DESC, id DESC", (fid,)).fetchall()]
    return info

@app.route("/api/firearms/<int:fid>/rounds")
def firearm_rounds(fid):
    conn = get_db()
    if not conn.execute("SELECT 1 FROM firearms WHERE id=?", (fid,)).fetchone():
        conn.close()
        return jsonify({"error": "firearm not found"}), 404
    out = _rounds_payload(conn, fid)
    conn.close()
    return jsonify(out)

@app.route("/api/firearms/<int:fid>/log", methods=["POST"])
def add_round_log(fid):
    data = request.json or {}
    rounds = _to_int(data.get("rounds"))
    if not rounds or rounds < 1:
        return jsonify({"error": "rounds must be at least 1"}), 400
    date = data.get("date") or datetime.date.today().isoformat()
    if not DATE_RE.match(str(date)):
        return jsonify({"error": "date must be YYYY-MM-DD"}), 400
    conn = get_db()
    if not conn.execute("SELECT 1 FROM firearms WHERE id=?", (fid,)).fetchone():
        conn.close()
        return jsonify({"error": "firearm not found"}), 404
    conn.execute("INSERT INTO round_log (firearm_id, date, rounds, note) VALUES (?,?,?,?)",
                 (fid, date, rounds, data.get("note") or None))
    conn.commit()
    out = _rounds_payload(conn, fid)
    conn.close()
    return jsonify(out), 201

@app.route("/api/round-log/<int:lid>", methods=["DELETE"])
def delete_round_log(lid):
    conn = get_db()
    row = conn.execute("SELECT firearm_id FROM round_log WHERE id=?", (lid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "entry not found"}), 404
    conn.execute("DELETE FROM round_log WHERE id=?", (lid,))
    conn.commit()
    out = _rounds_payload(conn, row["firearm_id"])
    conn.close()
    return jsonify(out)

# ── Lands ─────────────────────────────────────────────────────
# Where each bullet touches the lands in a rifle, measured as CBTO and COAL. One entry per bullet; the bullet is
# kept as text (maker, type, weight) like a load's, so it still reads right if the inventory item goes.
# Jump = touch CBTO - the load's base to ogive (negative is a jam).
def _same_bullet(a, b):
    """Same bullet: they share a name (see _bullet_names), and their makers and weights agree where both are given.
    Spelling must match exactly (case aside): a near miss is a different bullet."""
    if not {n.lower() for n in _bullet_names(a)} & {n.lower() for n in _bullet_names(b)}:
        return False
    ma, mb = (str(x.get("bullet_manufacturer") or "").strip().lower() for x in (a, b))
    if ma and mb and ma != mb:
        return False
    wa, wb = _to_float(a.get("bullet_weight")), _to_float(b.get("bullet_weight"))
    return not (wa and wb and abs(wa - wb) > 0.05)

def _inv_bullet(row):
    """An inventory bullet in the shape _same_bullet compares."""
    return {"bullet_manufacturer": row["brand"], "bullet_type": row["name"], "bullet_weight": row["weight_grains"]}

def _lands_list(conn, fid):
    """The rifle's entries, each flagged if no inventory bullet matches it and counted against the loads that use it
    (none usually means the bullet is spelled differently in the loads)."""
    inv = [_inv_bullet(r) for r in conn.execute("SELECT brand, name, weight_grains FROM inventory WHERE category='Bullets'")]
    loads = [dict(r) for r in conn.execute("SELECT bullet_manufacturer, bullet_type, bullet_weight FROM loads WHERE bullet_type IS NOT NULL")]
    out = []
    for r in conn.execute("SELECT * FROM lands WHERE firearm_id=? ORDER BY bullet_manufacturer, bullet_type, bullet_weight",
                          (fid,)).fetchall():
        d = dict(r)
        d["in_inventory"] = any(_same_bullet(d, b) for b in inv)
        d["loads"] = sum(1 for l in loads if _same_bullet(d, l))
        out.append(d)
    return out

@app.route("/api/firearms/<int:fid>/lands")
def list_lands(fid):
    conn = get_db()
    out = _lands_list(conn, fid)
    conn.close()
    return jsonify(out)

@app.route("/api/firearms/<int:fid>/lands", methods=["POST"])
def save_lands(fid):
    """Add a bullet's measurement, or replace it if that bullet is already listed for this rifle."""
    data = request.json or {}
    rec = {"bullet_manufacturer": str(data.get("bullet_manufacturer") or "").strip() or None,
           "bullet_type": str(data.get("bullet_type") or "").strip(),
           "bullet_weight": _to_float(data.get("bullet_weight")) or None,
           "touch_cbto": _to_float(data.get("touch_cbto")) or None,
           "touch_coal": _to_float(data.get("touch_coal")) or None}
    if not rec["bullet_type"]:
        return jsonify({"error": "enter the bullet"}), 400
    if not (rec["touch_cbto"] or rec["touch_coal"]):
        return jsonify({"error": "enter the CBTO or COAL at touch"}), 400
    conn = get_db()
    if not conn.execute("SELECT 1 FROM firearms WHERE id=?", (fid,)).fetchone():
        conn.close()
        return jsonify({"error": "firearm not found"}), 404
    lid = _to_int(data.get("id"))
    same = next((r for r in _lands_list(conn, fid) if r["id"] == lid or _same_bullet(r, rec)), None)
    if same:
        conn.execute("UPDATE lands SET bullet_manufacturer=?, bullet_type=?, bullet_weight=?, touch_cbto=?, touch_coal=? WHERE id=?",
                     (*rec.values(), same["id"]))
    else:
        conn.execute("INSERT INTO lands (firearm_id, bullet_manufacturer, bullet_type, bullet_weight, touch_cbto, touch_coal) "
                     "VALUES (?,?,?,?,?,?)", (fid, *rec.values()))
    conn.commit()
    out = _lands_list(conn, fid)
    conn.close()
    return jsonify(out)

@app.route("/api/lands/<int:lid>", methods=["DELETE"])
def delete_lands(lid):
    conn = get_db()
    row = conn.execute("SELECT firearm_id FROM lands WHERE id=?", (lid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "entry not found"}), 404
    conn.execute("DELETE FROM lands WHERE id=?", (lid,))
    conn.commit()
    out = _lands_list(conn, row["firearm_id"])
    conn.close()
    return jsonify(out)

def _jump(conn, fid, lot, cache):
    """Jump for a session: its rifle's touch CBTO for its load's bullet, minus the load's base to ogive.
    Returns (jump, ambiguous): when entries with different CBTOs could all be the load's bullet (say the load has no
    weight and the rifle lists 140 and 147 gr), it doesn't guess: (None, True)."""
    if not fid or not lot: return None, False
    if lot not in cache["loads"]:
        r = conn.execute("SELECT * FROM loads WHERE lot_number=?", (lot,)).fetchone()
        cache["loads"][lot] = dict(r) if r else None
    if fid not in cache["lands"]:
        cache["lands"][fid] = [dict(r) for r in conn.execute("SELECT * FROM lands WHERE firearm_id=?", (fid,)).fetchall()]
    load = cache["loads"][lot]
    if not load or not load.get("base_to_ogive"): return None, False
    touches = {e["touch_cbto"] for e in cache["lands"][fid] if e["touch_cbto"] and _same_bullet(e, load)}
    if len(touches) != 1: return None, len(touches) > 1
    return round(touches.pop() - load["base_to_ogive"], 4), False

# ── Performance ───────────────────────────────────────────────
# A timed stage can be shot as several strings (rapid fire: two strings with a magazine change between). In fast fire,
# where the typical gap between shots is under STRING_FAST_S, a pause longer than STRING_GAP_S starts a new string. Slow
# fire (a shot every 30 s or so) is always one string, however long a pause in it. The page never splits shots itself:
# each shot comes from the server with its string number.
STRING_GAP_S = 20
STRING_FAST_S = 10

def _string_groups(conn, pid):
    """The session's record shots with times, as a list of strings, each a list of (shot id, ts) in time order."""
    shots = sorted(((r["id"], r["ts"]) for r in conn.execute(
        "SELECT id, ts FROM shotmarker_shots WHERE performance_id=? AND sighter=0 AND ts IS NOT NULL", (pid,))),
        key=lambda x: x[1])
    if not shots:
        return []
    gaps = [(b[1] - a[1]) / 1000.0 for a, b in zip(shots, shots[1:])]
    if not gaps:
        return [shots]
    typical = sorted(gaps)[len(gaps) // 2]
    limit = STRING_GAP_S if typical < STRING_FAST_S else float("inf")
    out = [[shots[0]]]
    for gap, shot in zip(gaps, shots[1:]):
        if gap > limit:
            out.append([])
        out[-1].append(shot)
    return out

def _string_times(conn, pid):
    """Seconds from first to last shot of each string in a session, or None when it has no timed shots."""
    groups = _string_groups(conn, pid)
    if sum(len(g) for g in groups) < 2:
        return None
    return [round((g[-1][1] - g[0][1]) / 1000.0, 3) for g in groups]

def _perf_dicts(conn, rows):
    """Performance rows as dicts; a session on a timed stage also gets its per-string times."""
    out, cache = [], {"loads": {}, "lands": {}}
    for r in rows:
        d = dict(r)
        d["string_times"] = _string_times(conn, d["id"]) if d.get("stage_time_limit") else None
        d["jump"], d["jump_ambiguous"] = _jump(conn, d.get("firearm_id"), d.get("lot_number"), cache)
        out.append(d)
    return out

@app.route("/api/performance")
def list_performance():
    lot = request.args.get("lot_number","")
    conn = get_db()
    if lot:
        rows = conn.execute("""
            SELECT p.*, f.name as firearm_name,
              (SELECT face_id FROM shotmarker_shots WHERE performance_id=p.id LIMIT 1) AS face_id,
              (SELECT (MAX(ts) - MIN(ts)) / 1000.0 FROM shotmarker_shots WHERE performance_id=p.id AND sighter=0) AS string_seconds,
              (SELECT time_limit FROM match_stages WHERE performance_id=p.id) AS stage_time_limit,
              (SELECT shots FROM match_stages WHERE performance_id=p.id) AS stage_shots FROM performance p
            LEFT JOIN firearms f ON p.firearm_id=f.id
            WHERE p.lot_number=? ORDER BY p.id DESC
        """, (lot,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT p.*, f.name as firearm_name,
              (SELECT face_id FROM shotmarker_shots WHERE performance_id=p.id LIMIT 1) AS face_id,
              (SELECT (MAX(ts) - MIN(ts)) / 1000.0 FROM shotmarker_shots WHERE performance_id=p.id AND sighter=0) AS string_seconds,
              (SELECT time_limit FROM match_stages WHERE performance_id=p.id) AS stage_time_limit,
              (SELECT shots FROM match_stages WHERE performance_id=p.id) AS stage_shots FROM performance p
            LEFT JOIN firearms f ON p.firearm_id=f.id
            ORDER BY p.id DESC
        """).fetchall()
    out = _perf_dicts(conn, rows)
    conn.close()
    return jsonify(out)

@app.route("/api/performance", methods=["POST"])
def create_performance():
    data = request.json or {}
    cols = ["lot_number","firearm_id","date","distance","distance_unit",
            "avg_velocity","std_dev","extreme_spread","group_size","group_x","group_y","group_unit","num_shots","position","notes",
            "muzzle_avg_velocity","muzzle_std_dev","muzzle_extreme_spread"]
    vals = {c: data.get(c) or None for c in cols}
    conn = get_db()
    cur = conn.execute(
        f"INSERT INTO performance ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})",
        list(vals.values())
    )
    conn.commit()
    row = conn.execute("""
        SELECT p.*, f.name as firearm_name,
              (SELECT face_id FROM shotmarker_shots WHERE performance_id=p.id LIMIT 1) AS face_id,
              (SELECT (MAX(ts) - MIN(ts)) / 1000.0 FROM shotmarker_shots WHERE performance_id=p.id AND sighter=0) AS string_seconds,
              (SELECT time_limit FROM match_stages WHERE performance_id=p.id) AS stage_time_limit,
              (SELECT shots FROM match_stages WHERE performance_id=p.id) AS stage_shots FROM performance p
        LEFT JOIN firearms f ON p.firearm_id=f.id WHERE p.id=?
    """, (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201

@app.route("/api/performance/<int:pid>", methods=["PUT"])
def update_performance(pid):
    data = request.json or {}
    cols = ["lot_number","firearm_id","date","distance","distance_unit",
            "avg_velocity","std_dev","extreme_spread","group_size","group_x","group_y","group_unit","num_shots","position","notes",
            "muzzle_avg_velocity","muzzle_std_dev","muzzle_extreme_spread"]
    vals = {c: data.get(c) or None for c in cols}
    sets = ", ".join(f"{c}=?" for c in vals)
    conn = get_db()
    old = conn.execute(
        "SELECT distance, distance_unit, group_unit, group_size, group_x, group_y FROM performance WHERE id=?",
        (pid,)).fetchone()
    conn.execute(f"UPDATE performance SET {sets} WHERE id=?", [*vals.values(), pid])
    # Group sizes are stored in MOA/mil, so changing the distance or unit leaves them stale.
    # Re-derive them from the saved shots, unless the group values were edited by hand here.
    if old:
        distance_changed = (not _same_num(old["distance"], vals["distance"])
                            or (old["distance_unit"] or "yd") != (vals["distance_unit"] or "yd"))
        changed = distance_changed or (old["group_unit"] or "MOA") != (vals["group_unit"] or "MOA")
        group_edited = any(not _same_num(old[k], vals[k]) for k in ("group_size", "group_x", "group_y"))
        if distance_changed:
            _sync_shot_geometry(conn, pid)   # the saved shots carry their own copy of the distance
        if changed and not group_edited:
            _refresh_group_angles(conn, pid)
    # Target face lives on the saved shots. Positions (mm) are measured, so they are kept as they are.
    face = str(data.get("face_id") or "").strip()
    if face:
        conn.execute("UPDATE shotmarker_shots SET face_id=? WHERE performance_id=?", (face, pid))
        _apply_rescore(conn, pid)
    if "use_score" in data:
        conn.execute("UPDATE performance SET use_score=? WHERE id=?",
                     (1 if data["use_score"] in (True, 1, "1", "true") else 0, pid))
    conn.commit()
    row = conn.execute("""
        SELECT p.*, f.name as firearm_name,
              (SELECT face_id FROM shotmarker_shots WHERE performance_id=p.id LIMIT 1) AS face_id,
              (SELECT (MAX(ts) - MIN(ts)) / 1000.0 FROM shotmarker_shots WHERE performance_id=p.id AND sighter=0) AS string_seconds,
              (SELECT time_limit FROM match_stages WHERE performance_id=p.id) AS stage_time_limit,
              (SELECT shots FROM match_stages WHERE performance_id=p.id) AS stage_shots FROM performance p
        LEFT JOIN firearms f ON p.firearm_id=f.id WHERE p.id=?
    """, (pid,)).fetchone()
    out = _perf_dicts(conn, [row])[0]
    conn.close()
    return jsonify(out)

def _same_num(a, b):
    try: return float(a or 0) == float(b or 0)
    except (TypeError, ValueError): return a == b

def _sync_shot_geometry(conn, pid):
    """Copy a session's current distance onto its saved shots and redo their per-shot MOA."""
    perf = conn.execute("SELECT distance, distance_unit FROM performance WHERE id=?", (pid,)).fetchone()
    d = _to_float(perf["distance"]) if perf else 0.0
    if not d:
        return
    unit = "m" if perf["distance_unit"] == "m" else "y"
    per_moa = 0.29088822 * d * (0.9144 if unit == "y" else 1)   # mm per MOA at this distance
    for r in conn.execute("SELECT id, x_mm, y_mm FROM shotmarker_shots WHERE performance_id=?", (pid,)).fetchall():
        conn.execute(
            "UPDATE shotmarker_shots SET distance=?, dist_unit=?, x_moa=?, y_moa=? WHERE id=?",
            (d, unit,
             round(r["x_mm"] / per_moa, 3) if r["x_mm"] is not None else None,
             round(r["y_mm"] / per_moa, 3) if r["y_mm"] is not None else None, r["id"]))

def _refresh_group_angles(conn, pid):
    shots = [dict(r) for r in conn.execute(
        "SELECT * FROM shotmarker_shots WHERE performance_id=? ORDER BY idx", (pid,)).fetchall()]
    stats = compute_stats(shots) if shots else None
    if not stats or not stats["num_shots"]:
        return
    perf = conn.execute("SELECT distance, distance_unit, group_unit FROM performance WHERE id=?", (pid,)).fetchone()
    dist_yd = float(perf["distance"]) if perf["distance"] else None
    if dist_yd and perf["distance_unit"] == "m":
        dist_yd *= 1.09361
    unit = perf["group_unit"] or "MOA"
    conn.execute(
        "UPDATE performance SET group_size=?, group_x=?, group_y=? WHERE id=?",
        (mm_to_angular(stats["group_size_mm"], dist_yd, unit),
         mm_to_angular(stats["group_x_mm"], dist_yd, unit),
         mm_to_angular(stats["group_y_mm"], dist_yd, unit), pid))

@app.route("/api/performance/<int:pid>", methods=["DELETE"])
def delete_performance(pid):
    conn = get_db()
    conn.execute("DELETE FROM paper_photos WHERE performance_id=?", (pid,))
    conn.execute("DELETE FROM performance WHERE id=?", (pid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── Courses of fire ───────────────────────────────────────────
def _to_int(v):
    try:
        if v is None or v == "": return None
        return int(float(v))
    except (TypeError, ValueError):
        return None

_TIME_FORMS = (
    (re.compile(r"(\d+):([0-5]?\d)"), lambda m: int(m.group(1)) * 60 + int(m.group(2))),                  # 20:00, 1:30
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes)"), lambda m: float(m.group(1)) * 60),   # 20 min
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)?"), lambda m: float(m.group(1))),       # 90, 90 s
)

def _clean_time_limit(raw, name):
    """Seconds allowed for a stage: blank means no limit. A bare number is seconds; "20 min" and "1:30" also work.
    Returns (seconds or None, error or None)."""
    if raw is None or raw == "":
        return None, None
    text = str(raw).strip().lower()
    n = None
    for pat, secs in _TIME_FORMS:
        m = pat.fullmatch(text)
        if m:
            n = secs(m)
            break
    if n is None or n < 1 or n != int(n):
        return None, f"stage '{name}': the time limit must be whole seconds, minutes like '20 min', or m:ss like '1:30' (at least 1 second)"
    return int(n), None

def _clean_course_stages(stages):
    """Stage list from the client -> (clean list, None) or (None, error text)."""
    if not isinstance(stages, list):
        return None, "stages must be a list"
    out = []
    for st in stages:
        st = st or {}
        name = str(st.get("name") or "").strip()
        shots = _to_int(st.get("shots"))
        if not name:
            return None, "every stage needs a name"
        if not shots or shots < 1:
            return None, f"stage '{name}' needs a shot count above 0"
        limit, err = _clean_time_limit(st.get("time_limit"), name)
        if err:
            return None, err
        out.append({"name": name, "distance": _to_float(st.get("distance")) or None,
                    "distance_unit": "m" if st.get("distance_unit") == "m" else "yd", "shots": shots,
                    "time_limit": limit})
    return out, None

def _course_json(row):
    d = dict(row)
    d["stages"] = json.loads(d["stages"] or "[]")
    return d

@app.route("/api/courses")
def list_courses():
    conn = get_db()
    rows = conn.execute("SELECT * FROM courses ORDER BY id").fetchall()
    conn.close()
    return jsonify([_course_json(r) for r in rows])

def _save_course(cid):
    data = request.json or {}
    name = str(data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    stages, err = _clean_course_stages(data.get("stages", []))
    if err:
        return jsonify({"error": err}), 400
    conn = get_db()
    try:
        if cid is None:
            cid = conn.execute("INSERT INTO courses(name, stages) VALUES(?,?)", (name, json.dumps(stages))).lastrowid
        else:
            conn.execute("UPDATE courses SET name=?, stages=? WHERE id=?", (name, json.dumps(stages), cid))
            # A time limit belongs to the course's rules, so matches entered on it follow a change (scores and shot counts
            # stay as entered). Stages are paired by name and distance; a stage renamed here keeps its old limit.
            for st in stages:
                conn.execute("UPDATE match_stages SET time_limit=? WHERE name=? AND IFNULL(distance,0)=IFNULL(?,0) "
                             "AND match_id IN (SELECT id FROM matches WHERE course_id=?)",
                             (st["time_limit"], st["name"], st["distance"], cid))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "a course with that name already exists"}), 409
    row = conn.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
    conn.close()
    return jsonify(_course_json(row)), (201 if request.method == "POST" else 200)

@app.route("/api/courses", methods=["POST"])
def create_course():
    return _save_course(None)

@app.route("/api/courses/<int:cid>", methods=["PUT"])
def update_course(cid):
    return _save_course(cid)

@app.route("/api/courses/<int:cid>", methods=["DELETE"])
def delete_course(cid):
    # Matches keep their own copy of the stages and the course name, so they are unaffected
    conn = get_db()
    conn.execute("DELETE FROM courses WHERE id=?", (cid,))
    conn.execute("UPDATE matches SET course_id=NULL WHERE course_id=?", (cid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── Matches ───────────────────────────────────────────────────
def _clean_match_stages(stages):
    """Validate a match's stage rows. Score is at most 10 a shot; X count at most the shot count."""
    if not isinstance(stages, list):
        return None, "stages must be a list"
    out, seen = [], set()
    for st in stages:
        st = st or {}
        name = str(st.get("name") or "").strip()
        shots = _to_int(st.get("shots"))
        if not name:
            return None, "every stage needs a name"
        if not shots or shots < 1:
            return None, f"stage '{name}' needs a shot count above 0"
        score, xc = _to_int(st.get("score")), _to_int(st.get("x_count"))
        if score is not None and not 0 <= score <= shots * 10:
            return None, f"stage '{name}': score must be between 0 and {shots * 10}"
        if xc is not None and not 0 <= xc <= shots:
            return None, f"stage '{name}': X count must be between 0 and {shots}"
        limit, err = _clean_time_limit(st.get("time_limit"), name)
        if err:
            return None, err
        pid = _to_int(st.get("performance_id"))
        if pid is not None:
            if pid in seen:
                return None, "a session can only be linked to one stage"
            seen.add(pid)
        out.append({"name": name, "distance": _to_float(st.get("distance")) or None,
                    "distance_unit": "m" if st.get("distance_unit") == "m" else "yd",
                    "shots": shots, "score": score, "x_count": xc, "performance_id": pid, "time_limit": limit})
    return out, None

def _match_json(conn, row):
    m = dict(row)
    m["stages"] = [dict(r) for r in conn.execute("""
        SELECT s.*, p.lot_number, p.date AS session_date, p.score_text, p.score_total, p.use_score,
               p.rescore_text, p.rescore_total,
               (SELECT (MAX(ts) - MIN(ts)) / 1000.0 FROM shotmarker_shots WHERE performance_id = s.performance_id AND sighter = 0) AS string_seconds
        FROM match_stages s LEFT JOIN performance p ON p.id = s.performance_id
        WHERE s.match_id=? ORDER BY s.idx, s.id""", (m["id"],)).fetchall()]
    for st in m["stages"]:
        st["string_times"] = _string_times(conn, st["performance_id"]) if st["performance_id"] and st["time_limit"] else None
    f = conn.execute("SELECT name FROM firearms WHERE id=?", (m["firearm_id"],)).fetchone() if m["firearm_id"] else None
    m["firearm_name"] = f["name"] if f else None
    return m

def _write_match(conn, mid, data, stages):
    cols = ["name", "date", "location", "entry_type", "course_id", "course_name", "firearm_id", "notes"]
    vals = {c: (data.get(c) or None) for c in cols}
    vals["course_id"] = _to_int(vals["course_id"])
    vals["firearm_id"] = _to_int(vals["firearm_id"])
    if vals["course_id"] and not vals["course_name"]:
        c = conn.execute("SELECT name FROM courses WHERE id=?", (vals["course_id"],)).fetchone()
        vals["course_name"] = c["name"] if c else None
    if mid is None:
        marks = ",".join(["?"] * len(cols))
        mid = conn.execute(f"INSERT INTO matches ({','.join(cols)}) VALUES ({marks})", list(vals.values())).lastrowid
    else:
        sets = ", ".join(c + "=?" for c in cols)
        conn.execute(f"UPDATE matches SET {sets} WHERE id=?", [*vals.values(), mid])
        conn.execute("DELETE FROM match_stages WHERE match_id=?", (mid,))
    for i, st in enumerate(stages):
        conn.execute(
            "INSERT INTO match_stages (match_id, idx, name, distance, distance_unit, shots, score, x_count, performance_id, time_limit) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (mid, i, st["name"], st["distance"], st["distance_unit"], st["shots"], st["score"], st["x_count"],
             st["performance_id"], st["time_limit"]))
    return mid

def _save_match(mid):
    data = request.json or {}
    if not str(data.get("name") or "").strip():
        return jsonify({"error": "name is required"}), 400
    conn = get_db()
    stages = data.get("stages")
    if stages is None:       # new match from a course: copy that course's stages
        c = conn.execute("SELECT name, stages FROM courses WHERE id=?", (_to_int(data.get("course_id")),)).fetchone()
        stages = json.loads(c["stages"]) if c else []
    stages, err = _clean_match_stages(stages)
    if err:
        conn.close()
        return jsonify({"error": err}), 400
    # A session belongs to at most one match
    for st in stages:
        if st["performance_id"] is None:
            continue
        other = conn.execute("SELECT m.name FROM match_stages s JOIN matches m ON m.id=s.match_id "
                             "WHERE s.performance_id=? AND s.match_id IS NOT ?", (st["performance_id"], mid)).fetchone()
        if other:
            conn.close()
            return jsonify({"error": f"that session is already part of '{other['name']}'"}), 409
    try:
        mid = _write_match(conn, mid, data, stages)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.close()
        return jsonify({"error": str(e)}), 400
    out = _match_json(conn, conn.execute("SELECT * FROM matches WHERE id=?", (mid,)).fetchone())
    conn.close()
    return jsonify(out), (201 if request.method == "POST" else 200)

@app.route("/api/matches")
def list_matches():
    conn = get_db()
    rows = conn.execute("SELECT * FROM matches ORDER BY date DESC, id DESC").fetchall()
    out = [_match_json(conn, r) for r in rows]
    conn.close()
    return jsonify(out)

@app.route("/api/matches", methods=["POST"])
def create_match():
    return _save_match(None)

@app.route("/api/matches/<int:mid>", methods=["PUT"])
def update_match(mid):
    return _save_match(mid)

@app.route("/api/matches/<int:mid>", methods=["DELETE"])
def delete_match(mid):
    conn = get_db()
    conn.execute("DELETE FROM matches WHERE id=?", (mid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── Version ───────────────────────────────────────────────────
@app.route("/api/version")
def app_version():
    return jsonify({"version": os.environ.get("APP_VERSION", "dev")})

# ── Stats ─────────────────────────────────────────────────────
@app.route("/api/stats")
def stats():
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) FROM loads").fetchone()[0]
    carts = conn.execute("SELECT COUNT(DISTINCT cartridge) FROM loads WHERE cartridge IS NOT NULL").fetchone()[0]
    inv   = conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
    guns  = conn.execute("SELECT COUNT(*) FROM firearms").fetchone()[0]
    conn.close()
    return jsonify({"total":total,"cartridges":carts,"inventory":inv,"firearms":guns})

# ── Autocomplete ──────────────────────────────────────────────
@app.route("/api/distinct/<column>")
def distinct_values(column):
    if column not in LOAD_COLUMNS: return jsonify([])
    conn = get_db()
    rows = conn.execute(
        f"SELECT DISTINCT {column} FROM loads WHERE {column} IS NOT NULL ORDER BY {column}"
    ).fetchall()
    conn.close()
    return jsonify([r[0] for r in rows])

@app.route("/api/inventory/names/<category>")
def inventory_names(category):
    conn = get_db()
    rows = conn.execute(
        "SELECT name, brand, weight_grains FROM inventory WHERE category=? ORDER BY name", (category,)
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

# ── Settings ──────────────────────────────────────────────────
@app.route("/api/settings")
def get_settings_api():
    return jsonify(get_settings())

@app.route("/api/settings", methods=["POST"])
def save_settings():
    data = request.json or {}
    conn = get_db()
    for k, v in data.items():
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v)))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── Backup ────────────────────────────────────────────────────
@app.route("/api/backup")
def backup_db():
    import tempfile, os
    src = get_db()
    buf = io.BytesIO()
    dst_path = None
    try:
        fd, dst_path = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        dst = sqlite3.connect(dst_path)
        src.backup(dst)
        dst.close()
        with open(dst_path, 'rb') as f:
            buf.write(f.read())
    finally:
        src.close()
        if dst_path:
            try: os.unlink(dst_path)
            except: pass
    buf.seek(0)
    filename = f"reloading_backup_{datetime.date.today().strftime('%Y%m%d')}.db"
    return Response(
        buf.read(),
        mimetype="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

# ── Export/Import ─────────────────────────────────────────────
@app.route("/api/export")
def export_csv():
    conn = get_db()
    rows = conn.execute("SELECT * FROM loads ORDER BY id DESC").fetchall()
    conn.close()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["id"]+LOAD_COLUMNS)
    for r in rows: w.writerow([r["id"]]+[r[c] for c in LOAD_COLUMNS])
    return Response(out.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition":"attachment; filename=reloading_log.csv"})

@app.route("/api/import", methods=["POST"])
def import_csv():
    file = request.files.get("file")
    if not file: return jsonify({"error":"No file"}), 400
    # utf-8-sig: Excel saves CSV with a byte-order mark, which would otherwise hide the first column's name
    try:
        text = file.stream.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return jsonify({"error": "This file isn't a UTF-8 CSV. Save it as \"CSV UTF-8\" and try again."}), 400
    reader = csv.DictReader(io.StringIO(text))
    count = skipped = 0
    conn = get_db()
    for row in reader:
        vals = {c: row.get(c) or None for c in LOAD_COLUMNS}
        cols = list(vals.keys())
        # A lot number already in the log is skipped, so importing an export again adds nothing twice
        cur = conn.execute(
            f"INSERT OR IGNORE INTO loads ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})",
            list(vals.values()))
        if cur.rowcount: count += 1
        else: skipped += 1
    conn.commit()
    conn.close()
    return jsonify({"imported": count, "skipped": skipped})

# ── Label PDF ─────────────────────────────────────────────────
@app.route("/api/loads/<int:load_id>/label")
def print_label(load_id):
    s = get_settings()
    # Require a matching key for unauthenticated label access
    expected_key = s.get("label_key", "")
    provided_key = request.args.get("key", "")
    if expected_key and provided_key != expected_key:
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    row = conn.execute("SELECT * FROM loads WHERE id=?", (load_id,)).fetchone()
    conn.close()
    if not row: return jsonify({"error":"Not found"}), 404
    r = dict(row)

    # 203 DPI thermal: 1pt = 203/72 = 2.819 dots. Keep values on clean dot boundaries.
    MM = 2.8346
    units = s.get("label_units", "mm")
    if units == "in":
        W = float(s.get("label_width_mm",  "50")) * inch
        H = float(s.get("label_height_mm", "30")) * inch
    else:
        W = float(s.get("label_width_mm",  "50")) * MM
        H = float(s.get("label_height_mm", "30")) * MM

    PAD      = 4
    HDR_FONT = 8
    VAL_FONT = 7
    LBL_FONT = 6
    FTR_FONT = 6

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(W, H))

    def val(key):
        v = r.get(key)
        return str(v) if v not in (None, "", "None") else ""

    def show(key):
        return s.get(f"label_show_{key}", "1") == "1"

    def clip(text, max_pts, font, size):
        while len(text) > 1 and c.stringWidth(text, font, size) > max_pts:
            text = text[:-1]
        return text

    # ── Header bar — taller for two lines ───────────────────────
    custom_name = s.get("label_name", "").strip()
    lot_str = val("lot_number")
    # Use taller header when we have two lines to show
    HDR_H = HDR_FONT + 14 if (custom_name and lot_str) else HDR_FONT + 7

    c.setFillColor(colors.black)
    c.rect(0, H - HDR_H, W, HDR_H, fill=1, stroke=0)
    c.setFillColor(colors.white)

    if show("cartridge"):
        cart = clip(val("cartridge") or "Unknown", W * 0.62 - PAD * 2, "Helvetica-Bold", HDR_FONT)
        c.setFont("Helvetica-Bold", HDR_FONT)
        # Vertically centre cartridge in header
        c.drawString(PAD, H - HDR_H + (HDR_H - HDR_FONT) / 2 - 1, cart)

    right_width = W * 0.40 - PAD
    if custom_name and lot_str:
        # Two lines: name on top, lot below
        name_y = H - HDR_H + (HDR_H - LBL_FONT) * 0.72
        lot_y  = H - HDR_H + (HDR_H - LBL_FONT) * 0.22
        c.setFont("Helvetica-Bold", LBL_FONT)
        c.drawRightString(W - PAD, name_y, clip(custom_name, right_width, "Helvetica-Bold", LBL_FONT))
        c.setFont("Helvetica", LBL_FONT)
        c.drawRightString(W - PAD, lot_y, clip(lot_str, right_width, "Helvetica", LBL_FONT))
    elif custom_name:
        c.setFont("Helvetica-Bold", LBL_FONT)
        c.drawRightString(W - PAD, H - HDR_H + (HDR_H - LBL_FONT) / 2 - 1, clip(custom_name, right_width, "Helvetica-Bold", LBL_FONT))
    elif lot_str:
        c.setFont("Helvetica", LBL_FONT)
        c.drawRightString(W - PAD, H - HDR_H + (HDR_H - LBL_FONT) / 2 - 1, clip(lot_str, right_width, "Helvetica", LBL_FONT))

    # ── Footer bar ───────────────────────────────────────────────
    FTR_H = FTR_FONT + 6   # ~12pt

    footer_fields = [
        ("date",            val("date")),
        ("case_type",       val("case_type")),
        ("annealed",        f"Ann:{val('annealed')}" if val("annealed") else ""),
        ("number_of_loads", f"Loads:{val('number_of_loads')}" if val("number_of_loads") else ""),
        ("rounds_made",     f"{val('rounds_made')}rds" if val("rounds_made") else ""),
    ]
    footer_parts = [text for key, text in footer_fields if show(key) and text]

    c.setFillColor(colors.HexColor("#DDDDDD"))
    c.rect(0, 0, W, FTR_H, fill=1, stroke=0)
    footer_text = clip("  |  ".join(footer_parts), W - PAD * 2, "Helvetica", FTR_FONT)
    c.setFillColor(colors.black)
    c.setFont("Helvetica", FTR_FONT)
    c.drawString(PAD, FTR_H - FTR_FONT - 1, footer_text)

    # ── Body ─────────────────────────────────────────────────────
    body_fields = []
    if show("bullet_manufacturer") or show("bullet_type"):
        parts = []
        if show("bullet_manufacturer") and val("bullet_manufacturer"):
            parts.append(val("bullet_manufacturer"))
        if show("bullet_type") and val("bullet_type"):
            parts.append(val("bullet_type"))
        body_fields.append(("BULLET", " ".join(parts) or "—"))
    if show("bullet_weight"):
        body_fields.append(("WT gr", val("bullet_weight")))
    if show("powder_type"):
        body_fields.append(("POWDER", val("powder_type")))
    if show("powder_weight"):
        body_fields.append(("CHG gr", val("powder_weight")))
    # COAL and BTO are alternate ways to give the same dimension, so they share one cell.
    # Older settings only had the COAL on/off switch, so fall back to it when no mode is saved.
    dims_mode = s.get("label_dims_mode") or ("auto" if show("cartridge_length") else "off")
    if dims_mode != "off":
        coal, bto = val("cartridge_length"), val("base_to_ogive")
        if dims_mode == "coal":   dims = [("COAL", coal)]
        elif dims_mode == "bto":  dims = [("BTO", bto)]
        else:                     dims = [(lbl, v) for lbl, v in (("COAL", coal), ("BTO", bto)) if v]
        if not dims: dims = [("COAL", "")]
        body_fields.append((" / ".join(d[0] for d in dims), " / ".join(d[1] for d in dims if d[1])))
    if show("primer"):
        body_fields.append(("PRIMER", val("primer")))

    if not body_fields:
        c.save(); buf.seek(0)
        return Response(buf.read(), mimetype="application/pdf",
            headers={"Content-Disposition": f"inline; filename=label_{load_id}.pdf"})

    # Pair into rows of 2
    pairs = []
    for i in range(0, len(body_fields), 2):
        left  = body_fields[i]
        right = body_fields[i+1] if i+1 < len(body_fields) else None
        pairs.append((left, right))

    BODY_TOP = H - HDR_H - 2
    BODY_BOT = FTR_H + 2
    BODY_H   = BODY_TOP - BODY_BOT
    ROW_H    = BODY_H / len(pairs)
    half     = (W - PAD * 3) / 2

    # ── Divider lines ─────────────────────────────────────────────
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.75)
    # Horizontal between rows
    for i in range(1, len(pairs)):
        y = BODY_BOT + i * ROW_H
        c.line(0, y, W, y)
    # Vertical between left/right cells
    for i, (left, right) in enumerate(pairs):
        if right:
            y0 = BODY_BOT + i * ROW_H
            c.line(half + PAD * 1.5, y0, half + PAD * 1.5, y0 + ROW_H)

    # ── Draw cell contents ───────────────────────────────────────
    def draw_cell(label, value, x, y, w, rh):
        v = clip(value if value else "—", w - 2, "Helvetica-Bold", VAL_FONT)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", LBL_FONT)
        c.drawString(x, y + rh - LBL_FONT - 0.5, label)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", VAL_FONT)
        c.drawString(x, y + 1, v)

    for i, (left, right) in enumerate(reversed(pairs)):
        y = BODY_BOT + i * ROW_H
        if right:
            draw_cell(left[0],  left[1],  PAD,        y, half, ROW_H)
            draw_cell(right[0], right[1], PAD*2+half, y, half, ROW_H)
        else:
            draw_cell(left[0], left[1], PAD, y, W - PAD*2, ROW_H)

    c.save(); buf.seek(0)
    return Response(buf.read(), mimetype="application/pdf",
        headers={"Content-Disposition": f"inline; filename=label_{load_id}.pdf"})

# ── Target PDF ────────────────────────────────────────────────
# An exact-size target from any ring face, scaled from the distance the face is made for to the distance it's shot
# at. Corner marks and a code on the page tell the photo tool the face and scale.
PAPER_IN = {"letter": (8.5, 11.0), "legal": (8.5, 14.0), "tabloid": (11.0, 17.0), "a4": (8.27, 11.69), "a3": (11.69, 16.54)}
TGT_MARGIN, TGT_MARK = 0.4, 0.5      # inches: the edge printers can't reach, and the corner mark's size
TGT_TOP, TGT_BOTTOM = 1.45, 1.0      # inches kept clear for the heading and for the scale bar
TGT_LABEL_GRAY = 0.15                # ring numbers on the black: dark gray, as lighter ones are taken for holes in a photo
TGT_TICK = 0.3                      # inches: the alignment marks at the middle of each edge

def target_layout(face, scale, nra, cal_in, paper):
    """Where everything goes on the page, in inches from the bottom left. Ring radii stay in mm.
    With `nra`, a reduced face shrinks each ring by (1 - scale) bullet radii, the way NRA reduced targets are made,
    so a shot scores what it would at full distance."""
    W, H = PAPER_IN[paper]
    shrink = (1 - scale) * cal_in * 25.4 / 2 if nra and scale < 1 else 0.0
    rings = sorted(({**rg, "r": rg["r"] * scale - shrink} for rg in face["rings"]), key=lambda rg: rg["r"])
    rings = [rg for rg in rings if rg["r"] > 0]
    room = min(W - 2 * TGT_MARGIN, H - TGT_TOP - TGT_BOTTOM)
    dark = [rg["r"] for rg in rings if rg.get("dark")]
    black_d = 2 * max(dark) / 25.4 if dark else 0.0
    out = {"W": W, "H": H, "cx": W / 2, "cy": TGT_BOTTOM + (H - TGT_TOP - TGT_BOTTOM) / 2,
           "rings": rings, "room": room, "black_d": black_d, "shrink": shrink}
    if not rings:
        out["error"] = "The rings shrink to nothing at this distance"
    elif black_d > room:
        out["error"] = f"The black ({black_d:.2f} in) doesn't fit on this paper ({room:.2f} in across). Pick larger paper or a shorter shooting distance."
    return out

def target_equivalent(rings):
    """The official NRA/CMP face these printed rings are, within 0.3 mm on every ring; None if there isn't one.
    ShotMarker's own scaled variants ("MR-1 x2/3", "NRA LR x0.8") aren't official targets, so they're left out."""
    key = target_equivalent_key(rings)
    return re.sub(r"\s*\(.*\)$", "", FACES[key]["name"]) if key else None

def target_equivalent_key(rings):
    want = [(rg["r"], str(rg["score"]), bool(rg.get("dark"))) for rg in rings]
    for key, f in FACES.items():
        if not key.startswith("NRA_") or " x" in f["name"] or f.get("polys"):
            continue
        have = sorted((rg["r"], str(rg["score"]), bool(rg.get("dark"))) for rg in f["rings"])
        if len(have) == len(want) and all(abs(a[0] - b[0]) <= 0.3 and a[1:] == b[1:] for a, b in zip(want, have)):
            return key
    return None

@app.route("/api/target.pdf")
def target_pdf():
    a = request.args
    key = a.get("face", "")
    face = FACES.get(key)
    if not face or face.get("polys"):
        return jsonify({"error": "Pick a target face with rings"}), 400
    paper = a.get("paper", "letter")
    if paper not in PAPER_IN:
        return jsonify({"error": "Unknown paper size"}), 400
    to_m = lambda v, u: v * 0.9144 if u == "yd" else v
    try:
        dist, fdist = float(a.get("dist")), float(a.get("fdist"))
        cal = float(a.get("cal") or 0.308)
    except (TypeError, ValueError):
        return jsonify({"error": "Distances must be numbers"}), 400
    if dist <= 0 or fdist <= 0:
        return jsonify({"error": "Distances must be more than 0"}), 400
    unit, funit = a.get("unit", "yd"), a.get("funit", "yd")
    scale = to_m(dist, unit) / to_m(fdist, funit)
    if not 0.05 <= scale <= 4 or not 0.1 <= cal <= 0.6:
        return jsonify({"error": "That distance or bullet size is out of range"}), 400
    L = target_layout(face, scale, a.get("nra") == "1", cal, paper)
    if "error" in L:
        return jsonify({"error": L["error"]}), 400
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics import renderPDF

    W, H, IN, MM = L["W"], L["H"], inch, inch / 25.4
    cx, cy = L["cx"] * IN, L["cy"] * IN
    dist_txt = f"{dist:g} {unit}"
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(W * IN, H * IN))
    c.setTitle(f"{face['name']} at {dist_txt}")
    c.setViewerPreference("PrintScaling", "None")   # asks the print dialog to start at Actual size, not Fit to page
    # Rings, outermost first, each filled with its own color so the inner ones sit on top; clipped to the margin
    c.saveState()
    clip = c.beginPath(); clip.rect(TGT_MARGIN * IN, TGT_MARGIN * IN, (W - 2 * TGT_MARGIN) * IN, (H - 2 * TGT_MARGIN) * IN)
    c.clipPath(clip, stroke=0, fill=0)
    c.setLineWidth(0.6)
    for rg in reversed(L["rings"]):
        dark = rg.get("dark")
        c.setFillColor(colors.black if dark else colors.white)
        c.setStrokeColor(colors.white if dark else colors.black)
        c.circle(cx, cy, rg["r"] * MM, stroke=1, fill=1)
    # Ring values along the right-hand side, the innermost one in the middle
    inner = 0.0
    for i, rg in enumerate(L["rings"]):
        band = (rg["r"] - inner) * MM
        size = min(14.0, band * (0.5 if i else 0.4))
        if size >= 5:
            c.setFillColor(colors.Color(*(TGT_LABEL_GRAY,) * 3) if rg.get("dark") else colors.black)
            c.setFont("Helvetica-Bold", size)
            x = cx if i == 0 else cx + (inner + rg["r"]) / 2 * MM
            c.drawCentredString(x, cy - size * 0.35, str(rg["score"]))
        inner = rg["r"]
    c.restoreState()
    # Clear bands for the heading and the scale bar
    c.setFillColor(colors.white)
    c.rect(0, (H - TGT_TOP) * IN, W * IN, TGT_TOP * IN, stroke=0, fill=1)
    c.rect(0, 0, W * IN, TGT_BOTTOM * IN, stroke=0, fill=1)
    # Corner marks: solid squares with a white center, for straightening a photo
    for x, y in ((TGT_MARGIN, TGT_MARGIN), (W - TGT_MARGIN - TGT_MARK, TGT_MARGIN),
                 (TGT_MARGIN, H - TGT_MARGIN - TGT_MARK), (W - TGT_MARGIN - TGT_MARK, H - TGT_MARGIN - TGT_MARK)):
        c.setFillColor(colors.black); c.rect(x * IN, y * IN, TGT_MARK * IN, TGT_MARK * IN, stroke=0, fill=1)
        c.setFillColor(colors.white); c.rect((x + 0.15) * IN, (y + 0.15) * IN, 0.2 * IN, 0.2 * IN, stroke=0, fill=1)
    # Alignment marks: short lines at the middle of each edge, in line with the aim point
    c.setStrokeColor(colors.black); c.setLineWidth(1)
    for x0, y0, x1, y1 in ((L["cx"], H - TGT_MARGIN, L["cx"], H - TGT_MARGIN - TGT_TICK),
                           (L["cx"], TGT_MARGIN, L["cx"], TGT_MARGIN + TGT_TICK),
                           (TGT_MARGIN, L["cy"], TGT_MARGIN + TGT_TICK, L["cy"]),
                           (W - TGT_MARGIN, L["cy"], W - TGT_MARGIN - TGT_TICK, L["cy"])):
        c.line(x0 * IN, y0 * IN, x1 * IN, y1 * IN)
    # Heading, kept clear of the top mark
    tx, ty = (TGT_MARGIN + TGT_MARK + 0.2) * IN, (H - TGT_MARGIN - 0.2) * IN
    title = f"{face['name']} at {dist_txt}"
    size = 12
    while size > 8 and c.stringWidth(title, "Helvetica-Bold", size) > cx - 0.12 * IN - tx:
        size -= 0.5
    c.setFillColor(colors.black); c.setFont("Helvetica-Bold", size)
    c.drawString(tx, ty, title)
    c.setFont("Helvetica", 7.5); c.setFillColor(colors.HexColor("#555555"))
    how = "Full size" if abs(scale - 1) < 1e-6 else f"Scaled x{scale:.3f}"
    if L["shrink"]:
        how += f", rings reduced for a {cal:.3f} in bullet"
    c.drawString(tx, ty - 0.22 * IN, how)
    equiv = target_equivalent(L["rings"])
    if equiv:
        c.setFont("Helvetica-Bold", 9); c.setFillColor(colors.black)
        c.drawString(tx, ty - 0.4 * IN, f"NRA/CMP equivalent: {equiv}")
    c.setFillColor(colors.black); c.setFont("Helvetica", 8)
    c.drawString(tx, ty - 0.66 * IN, "Date ____________   Load ____________   Rifle ____________")
    # Code with the face and scale, for the photo tool
    code = f"RLT1|{key}|{scale:.5f}|{1 if L['shrink'] else 0}|{cal:.3f}|{paper}"
    w = qr.QrCodeWidget(code, barLevel="M")
    b = w.getBounds(); size = 0.8 * IN
    d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0]); d.add(w)
    renderPDF.draw(d, c, (W - TGT_MARGIN - TGT_MARK - 0.15) * IN - size, (H - TGT_MARGIN) * IN - size)
    # Scale bar: 4 in, or 10 cm on metric paper
    metric = paper.startswith("a")
    length, step, labels, unit_txt = (10 / 2.54, 1 / 2.54, 10, "cm") if metric else (4.0, 0.25, 4, "in")
    bx, by = (W - length) / 2 * IN, (TGT_MARGIN + 0.32) * IN
    c.setStrokeColor(colors.black); c.setLineWidth(0.6); c.line(bx, by, bx + length * IN, by)
    ticks = round(length / step)
    per = ticks // labels
    c.setFont("Helvetica", 6.5); c.setFillColor(colors.black)
    for i in range(ticks + 1):
        big = i % per == 0
        c.line(bx + i * step * IN, by, bx + i * step * IN, by + (0.12 if big else 0.06) * IN)
        if big:
            c.drawCentredString(bx + i * step * IN, by + 0.16 * IN, str(i // per))
    c.drawString(bx + length * IN + 4, by + 0.16 * IN, unit_txt)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawRightString(cx - 0.12 * IN, by - 0.18 * IN,              # left of the bottom mark
        f"Print at Actual size (100%). This bar should measure exactly {'10 cm' if metric else '4 in'}.")
    c.showPage(); c.save(); buf.seek(0)
    name = re.sub(r"[^A-Za-z0-9]+", "_", f"target {face['name']} {dist_txt}").strip("_")
    return Response(buf.read(), mimetype="application/pdf",
        headers={"Content-Disposition": f"inline; filename={name}.pdf"})

# ── Paper target photos ───────────────────────────────────────
@app.route("/api/paper/scan", methods=["POST"])
def paper_scan_photo():
    """A photo of a paper target: straightened, with the aim point, the rings and suggested holes (paper_scan.py).
    A target printed by the app is read from its code; for an official face the person picks `face`."""
    f = request.files.get("photo")
    if not f:
        return jsonify({"error": "No photo"}), 400
    try:
        bullet_mm = float(request.form.get("bullet_in") or 0.308) * 25.4
    except ValueError:
        return jsonify({"error": "The bullet diameter must be a number"}), 400
    import paper_scan

    def printed(code):
        face = FACES.get(code["face"])
        if not face or face.get("polys") or code["paper"] not in PAPER_IN or not 0.05 <= code["scale"] <= 4:
            return None
        L = target_layout(face, code["scale"], code["nra"], code["cal"], code["paper"])
        page = {"W": L["W"], "H": L["H"], "mark_center": TGT_MARGIN + TGT_MARK / 2, "cx": L["cx"],
                "cy_top": L["H"] - L["cy"], "top": TGT_TOP, "bottom": TGT_BOTTOM, "margin": TGT_MARGIN}
        return page, [{"r": rg["r"], "score": rg["score"], "dark": bool(rg.get("dark"))} for rg in L["rings"]]
    try:
        res = paper_scan.scan(f.stream.read(), FACES, printed, request.form.get("face") or None, bullet_mm)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    # The face the shots are scored on: the official one these rings are, or the printed face at its scale
    code = res.get("code")
    if code:
        key = target_equivalent_key(res["rings"])
        if not key:
            key = f"{code['face']}@{code['scale']:g}" + (f"r{code['cal']:g}" if code["nra"] and code["scale"] < 1 else "")
        res["face_id"] = key
    else:
        res["face_id"] = res["face"]
    res["face_name"] = (get_face(res["face_id"]) or {}).get("name", res["face_id"])
    res["bullet_mm"] = round(bullet_mm, 2)
    return jsonify(res)

PHOTO_MAX_SIDE = 2000      # px: a stored target photo is about 0.1 mm a pixel or finer, and a few hundred KB

@app.route("/api/performance/<int:pid>/photo", methods=["POST"])
def save_paper_photo(pid):
    """Keep a paper target's straightened photo with its session, so the viewer can show the holes on it.
    Body: {image: a JPEG data URL, px_per_mm, center: [x, y], size: [w, h]} as the scan returned them."""
    import base64
    data = request.json or {}
    try:
        raw = base64.b64decode(str(data.get("image", "")).split(",", 1)[-1], validate=False)
        k, (cx, cy), (w, h) = float(data["px_per_mm"]), data["center"], data["size"]
        cx, cy, w, h = float(cx), float(cy), int(w), int(h)
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "The photo couldn't be read"}), 400
    if raw[:2] != b"\xff\xd8":
        return jsonify({"error": "The photo must be a JPEG"}), 400
    if max(w, h) > PHOTO_MAX_SIDE:
        import cv2, numpy as np
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return jsonify({"error": "The photo couldn't be read"}), 400
        f = PHOTO_MAX_SIDE / max(img.shape[:2])
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        raw = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
        k, cx, cy, w, h = k * f, cx * f, cy * f, img.shape[1], img.shape[0]
    conn = get_db()
    if not conn.execute("SELECT 1 FROM performance WHERE id=?", (pid,)).fetchone():
        conn.close()
        return jsonify({"error": "Performance record not found"}), 404
    conn.execute("INSERT OR REPLACE INTO paper_photos (performance_id, jpeg, px_per_mm, cx, cy, w, h) VALUES (?,?,?,?,?,?,?)",
                 (pid, raw, k, cx, cy, w, h))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "bytes": len(raw)})

@app.route("/api/performance/<int:pid>/photo-geometry", methods=["POST"])
def paper_photo_geometry(pid):
    """The aim point and scale of a kept photo, when they were set again by hand (Scale) while editing its holes."""
    data = request.json or {}
    try:
        k, (cx, cy) = float(data["px_per_mm"]), data["center"]
        cx, cy = float(cx), float(cy)
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Scale and center are needed"}), 400
    conn = get_db()
    conn.execute("UPDATE paper_photos SET px_per_mm=?, cx=?, cy=? WHERE performance_id=?", (k, cx, cy, pid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/performance/<int:pid>/photo-info")
def paper_photo_info(pid):
    conn = get_db()
    r = conn.execute("SELECT px_per_mm, cx, cy, w, h FROM paper_photos WHERE performance_id=?", (pid,)).fetchone()
    conn.close()
    if not r:
        return jsonify({"photo": None})
    return jsonify({"photo": {"src": f"/api/performance/{pid}/photo", "px_per_mm": r["px_per_mm"],
                              "center": [r["cx"], r["cy"]], "size": [r["w"], r["h"]]}})

@app.route("/api/performance/<int:pid>/photo")
def paper_photo(pid):
    conn = get_db()
    r = conn.execute("SELECT jpeg FROM paper_photos WHERE performance_id=?", (pid,)).fetchone()
    conn.close()
    if not r:
        return jsonify({"error": "No photo"}), 404
    return Response(bytes(r["jpeg"]), mimetype="image/jpeg", headers={"Cache-Control": "private, no-cache"})

# ── ShotMarker ────────────────────────────────────────────────

@app.route("/api/shotmarker/upload", methods=["POST"])
def shotmarker_upload():
    """Accept a .tar export, decode it, return session data (no DB write)."""
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No file"}), 400
    tmp = tempfile.NamedTemporaryFile(suffix=".tar", delete=False)
    f.save(tmp.name)
    try:
        sessions = decode_tar(tmp.name)
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        os.unlink(tmp.name)
    # Say which shots are already saved, and in which sessions: a shot's timestamp (ms) is unique to it. A string
    # split between loads has some shots saved; `saved` is None when none are.
    conn = get_db()
    for sess in sessions:
        stamps = [sh.get("ts") for sh in sess.get("shots", []) if sh.get("ts")]
        rows = conn.execute(
            f"""SELECT s.ts, p.id, p.lot_number, p.date FROM shotmarker_shots s JOIN performance p ON p.id = s.performance_id
                WHERE s.ts IN ({','.join('?' * len(stamps))}) ORDER BY p.id""", stamps).fetchall() if stamps else []
        done = {r["ts"] for r in rows}
        for sh in sess.get("shots", []):
            sh["saved"] = sh.get("ts") in done
        in_sessions = list({r["id"]: {"id": r["id"], "lot_number": r["lot_number"], "date": r["date"]} for r in rows}.values())
        n = sum(1 for sh in sess.get("shots", []) if sh["saved"])
        sess["saved"] = {"shots": n, "all": n == len(sess.get("shots", [])), "sessions": in_sessions} if n else None
    conn.close()
    return jsonify(sessions)

@app.route("/api/performance/<int:pid>/shots", methods=["GET"])
def get_perf_shots(pid):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM shotmarker_shots WHERE performance_id=? ORDER BY idx",
        (pid,)
    ).fetchall()
    shots = [dict(r) for r in rows]
    # On a timed stage each record shot says which string it belongs to (0, 1, ...); elsewhere it is one string
    if conn.execute("SELECT 1 FROM match_stages WHERE performance_id=? AND time_limit IS NOT NULL", (pid,)).fetchone():
        number = {sid: n for n, g in enumerate(_string_groups(conn, pid)) for sid, _ in g}
        for s in shots:
            s["string"] = number.get(s["id"])
    conn.close()
    return jsonify(shots)

@app.route("/api/performance/<int:pid>/shots", methods=["POST"])
def save_perf_shots(pid):
    """Save selected shots for a performance record, auto-update perf stats."""
    data = request.json or {}
    shots    = data.get("shots", [])
    face_id  = data.get("face_id", "")
    distance = data.get("distance")
    dist_unit= data.get("dist_unit", "y")
    bullet   = data.get("bullet_d_mm", 7.82)

    conn = get_db()
    # Verify performance record exists
    row = conn.execute("SELECT id FROM performance WHERE id=?", (pid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Performance record not found"}), 404

    # Replace existing shots
    conn.execute("DELETE FROM shotmarker_shots WHERE performance_id=?", (pid,))
    cols = ["performance_id","idx","label","score","sighter",
            "x_mm","y_mm","x_moa","y_moa","v_fps","temp_c","ts",
            "face_id","distance","dist_unit","bullet_d_mm"]
    for s in shots:
        conn.execute(
            f"INSERT INTO shotmarker_shots ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})",
            [pid, s.get("idx"), s.get("label"), s.get("score"),
             1 if s.get("sighter") else 0,
             s.get("x_mm"), s.get("y_mm"), s.get("x_moa"), s.get("y_moa"),
             s.get("v_fps"), s.get("temp_c"), s.get("ts"),
             face_id, distance, dist_unit, bullet]
        )

    # A fresh import means the score is the device's original again, so it's trusted, unless the person adding
    # the session unticked "Use score"
    _store_score(conn, pid)
    use = 0 if data.get("use_score") is False else 1
    conn.execute("UPDATE performance SET use_score=?, orig_face=?, rescore_text=NULL, rescore_total=NULL, rescore_face=NULL WHERE id=?",
                 (use, face_id or None, pid))
    # Upload Sessions can set a string's distance and target face before saving: the shots take the session's
    # distance (their MOA redone), and a different face scores them again, keeping ShotMarker's own score
    if data.get("resync"):
        _sync_shot_geometry(conn, pid)
    override = str(data.get("face_override") or "").strip()
    if override and override != face_id:
        conn.execute("UPDATE shotmarker_shots SET face_id=? WHERE performance_id=?", (override, pid))
        _apply_rescore(conn, pid)

    # Auto-update performance stats from selected record shots
    stats = compute_stats(shots)
    sets, vals = [], []
    if stats["num_shots"]:
        # Get current performance record to retrieve distance and unit for conversion
        perf = conn.execute("SELECT distance, distance_unit, group_unit FROM performance WHERE id=?", (pid,)).fetchone()
        dist_yd  = float(perf["distance"]) if perf and perf["distance"] else None
        dist_unit = perf["distance_unit"] if perf else "yd"
        grp_unit  = perf["group_unit"] if perf else "MOA"

        # Convert distance to yards for angular conversion
        if dist_unit == "m" and dist_yd:
            dist_yd = dist_yd * 1.09361

        # Convert group measurements from mm to angular units
        group_size = mm_to_angular(stats["group_size_mm"], dist_yd, grp_unit)
        group_x    = mm_to_angular(stats["group_x_mm"],   dist_yd, grp_unit)
        group_y    = mm_to_angular(stats["group_y_mm"],   dist_yd, grp_unit)

        sets += ["num_shots=?", "group_size=?","group_x=?","group_y=?"]
        vals += [stats["num_shots"], group_size, group_x, group_y]
        # Shots with no speeds (a paper target) leave the session's velocities as they are
        if stats["avg_velocity"] is not None:
            sets += ["avg_velocity=?","std_dev=?","extreme_spread=?"]
            vals += [stats["avg_velocity"], stats["std_dev"], stats["extreme_spread"]]

    if sets:
        conn.execute(f"UPDATE performance SET {','.join(sets)} WHERE id=?", vals+[pid])

    conn.commit()
    conn.close()
    return jsonify({"ok": True, "stats": stats})

@app.route("/api/performance/<int:pid>/shots", methods=["DELETE"])
def delete_perf_shots(pid):
    conn = get_db()
    conn.execute("DELETE FROM shotmarker_shots WHERE performance_id=?", (pid,))
    conn.execute("UPDATE performance SET score_text=NULL, score_total=NULL, orig_face=NULL, "
                 "rescore_text=NULL, rescore_total=NULL, rescore_face=NULL WHERE id=?", (pid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ── Chronograph (Garmin CSV) → muzzle velocity ────────────────
def _clock24(t):
    """A shot time as 24-hour "HH:MM:SS". The xlsx export writes "12:31:51 PM" (with a narrow space before PM)."""
    t = (t or "").replace("\u202f", " ").replace("\u00a0", " ").strip()
    m = re.match(r"^(\d{1,2}):(\d{2}):(\d{2})\s*([AaPp])\.?[Mm]\.?$", t)
    if not m:
        return t
    h = int(m.group(1)) % 12 + (12 if m.group(4).upper() == "P" else 0)
    return f"{h:02d}:{m.group(2)}:{m.group(3)}"

def parse_garmin_csv(text):
    """Parse a Garmin Xero session export into shots (speeds stored as fps)."""
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text.lstrip("﻿")), skipinitialspace=True)]
    return parse_garmin_rows(rows)

def parse_garmin_rows(rows):
    """One Garmin session from its rows of cells (a CSV file, or one tab of the xlsx export)."""
    rows = [[str(c if c is not None else "").strip() for c in r] for r in rows]
    title = rows[0][0] if rows and rows[0] else ""
    head_i = next((i for i, r in enumerate(rows) if r and r[0] == "#"), None)
    if head_i is None:
        raise ValueError("This doesn't look like a Garmin chronograph export")

    cols, to_fps = {}, 1.0
    for j, h in enumerate(rows[head_i]):
        h = h.upper()
        if h.startswith("SPEED"):
            cols["speed"] = j
            if "M/S" in h or "MPS" in h: to_fps = 3.28084
        elif h.startswith("KE"):            cols["ke"] = j
        elif h.startswith("POWER FACTOR"):  cols["pf"] = j
        elif h == "TIME":                   cols["time"] = j
        elif h == "CLEAN BORE":             cols["clean"] = j
        elif h == "COLD BORE":              cols["cold"] = j
        elif h == "SHOT NOTES":             cols["notes"] = j
    if "speed" not in cols:
        raise ValueError("No speed column found in this file")

    def cell(r, key):
        j = cols.get(key)
        return r[j] if j is not None and j < len(r) else ""
    def flag(v): return v.lower() not in ("", "0", "no", "false", "-")
    def num(v):
        f = _to_float(v)
        return f if f else None

    shots = []
    for r in rows[head_i + 1:]:
        if not r or not r[0].isdigit():
            break
        speed = _to_float(cell(r, "speed")) * to_fps
        if speed <= 0:
            continue
        shots.append({
            "idx": int(r[0]), "speed_fps": round(speed, 1), "time": _clock24(cell(r, "time")),
            "clean_bore": flag(cell(r, "clean")), "cold_bore": flag(cell(r, "cold")),
            "notes": cell(r, "notes"), "ke": num(cell(r, "ke")), "power_factor": num(cell(r, "pf")),
        })
    if not shots:
        raise ValueError("No shots found in this file")

    date = None
    for r in rows:
        if r and r[0].upper() == "DATE" and len(r) > 1:
            v = r[1].replace("\u202f", " ").replace("\u00a0", " ")
            for fmt in ("%B %d, %Y at %H:%M", "%B %d, %Y at %I:%M %p"):
                try: date = datetime.datetime.strptime(v, fmt).date().isoformat(); break
                except ValueError: pass
    return {"title": title, "date": date, "shots": shots}

XLSX_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
           "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
           "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}

def _xlsx_sheets(data):
    """Each tab of an .xlsx file as (name, rows of cell text). Reads the file's XML directly, so no spreadsheet
    library is needed; only plain values are read (the Garmin export has no formulas)."""
    import zipfile, xml.etree.ElementTree as ET
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", XLSX_NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{XLSX_NS['m']}}}t")))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("rel:Relationship", XLSX_NS)}
    def col(ref):
        n = 0
        for ch in re.match(r"[A-Z]+", ref).group(0): n = n * 26 + ord(ch) - 64
        return n - 1
    out = []
    for sh in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", XLSX_NS):
        target = rels[sh.get(f"{{{XLSX_NS['r']}}}id")].lstrip("/")
        path = target if target.startswith("xl/") else "xl/" + target
        rows = []
        for row in ET.fromstring(z.read(path)).iter(f"{{{XLSX_NS['m']}}}row"):
            cells = {}
            for c in row.findall("m:c", XLSX_NS):
                t, v = c.get("t"), c.find("m:v", XLSX_NS)
                if t == "s" and v is not None:   val = shared[int(v.text)]
                elif t == "inlineStr":           val = "".join(x.text or "" for x in c.iter(f"{{{XLSX_NS['m']}}}t"))
                else:                            val = v.text if v is not None else ""
                cells[col(c.get("r"))] = val
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
        out.append((sh.get("name"), rows))
    return out

def parse_garmin_xlsx(data):
    """A Garmin xlsx export: one tab per session. Tabs that aren't chronograph sessions are skipped."""
    sessions = []
    for name, rows in _xlsx_sheets(data):
        try: g = parse_garmin_rows(rows)
        except ValueError: continue
        g["tab"] = name
        sessions.append(g)
    if not sessions:
        raise ValueError("No Garmin sessions found in this file")
    return sessions

def _update_muzzle_stats(conn, pid):
    shots = [{"v_fps": r["speed_fps"]} for r in conn.execute(
        "SELECT speed_fps FROM chrono_shots WHERE performance_id=? ORDER BY idx", (pid,)).fetchall()]
    stats = compute_stats(shots)
    conn.execute(
        "UPDATE performance SET muzzle_avg_velocity=?, muzzle_std_dev=?, muzzle_extreme_spread=? WHERE id=?",
        (stats["avg_velocity"], stats["std_dev"], stats["extreme_spread"], pid))
    return stats

@app.route("/api/chrono/upload", methods=["POST"])
def chrono_upload():
    """Read a Garmin CSV and return its shots (no DB write). An xlsx export (several sessions, one per tab) comes
    back as {"sessions": [...]}."""
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No file"}), 400
    data = f.read()
    try:
        if data[:2] == b"PK":                    # xlsx is a zip file
            try: return jsonify({"sessions": parse_garmin_xlsx(data)})
            except ValueError: raise
            except Exception as e:               # not a real xlsx: a bad zip, missing parts, broken XML
                raise ValueError("Could not read this spreadsheet") from e
        return jsonify(parse_garmin_csv(data.decode("utf-8-sig", errors="replace")))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/performance/<int:pid>/chrono", methods=["GET"])
def get_perf_chrono(pid):
    conn = get_db()
    rows = conn.execute("SELECT * FROM chrono_shots WHERE performance_id=? ORDER BY idx", (pid,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/performance/<int:pid>/chrono", methods=["POST"])
def save_perf_chrono(pid):
    """Replace a session's chronograph shots and recompute its muzzle velocity stats."""
    shots = [s for s in (request.json or {}).get("shots", []) if _to_float(s.get("speed_fps")) > 0]
    conn = get_db()
    if not conn.execute("SELECT id FROM performance WHERE id=?", (pid,)).fetchone():
        conn.close()
        return jsonify({"error": "Performance record not found"}), 404
    conn.execute("DELETE FROM chrono_shots WHERE performance_id=?", (pid,))
    for n, s in enumerate(shots, 1):
        conn.execute(
            """INSERT INTO chrono_shots (performance_id, idx, speed_fps, time, clean_bore, cold_bore,
                                         notes, ke, power_factor, sm_idx)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (pid, s.get("idx") or n, _to_float(s["speed_fps"]), s.get("time"),
             1 if s.get("clean_bore") else 0, 1 if s.get("cold_bore") else 0,
             s.get("notes"), s.get("ke"), s.get("power_factor"), s.get("sm_idx")))
    stats = _update_muzzle_stats(conn, pid)
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "stats": stats})

@app.route("/api/performance/<int:pid>/chrono", methods=["DELETE"])
def delete_perf_chrono(pid):
    conn = get_db()
    conn.execute("DELETE FROM chrono_shots WHERE performance_id=?", (pid,))
    _update_muzzle_stats(conn, pid)
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
