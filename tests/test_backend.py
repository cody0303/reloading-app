"""Backend tests. No installs needed: Flask and reportlab are replaced with tiny stubs, app.py is
run against a throwaway SQLite file, and its functions are called directly.

    python tests/test_backend.py
"""
import io, os, sys, types, shutil, sqlite3, tempfile

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")
TMP = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(TMP, "test.db")
sys.path.insert(0, ROOT)


def mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


class FakeApp:
    def __init__(self, *a, **k): self.wsgi_app = None
    def route(self, *a, **k): return lambda f: f

class Req:
    json = None
    files = {}
    args = {}

request = Req()
mod("flask", Flask=FakeApp, jsonify=lambda o=None, **k: o, request=request,
    send_from_directory=lambda *a, **k: None, Response=object)
mod("werkzeug"); mod("werkzeug.middleware")
mod("werkzeug.middleware.proxy_fix", ProxyFix=lambda app, **k: app)
mod("reportlab"); mod("reportlab.lib", colors=None); mod("reportlab.lib.pagesizes", inch=72)
mod("reportlab.pdfgen", canvas=None)

ns = {"__name__": "app_under_test", "__file__": os.path.join(ROOT, "app.py")}
exec(compile(open(os.path.join(ROOT, "app.py"), encoding="utf-8").read(), "app.py", "exec"), ns)

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)) if (extra and not cond) else ""))

def call(fn, body=None, *a):
    request.json = body
    r = fn(*a)
    return r[0] if isinstance(r, tuple) else r

con = sqlite3.connect(os.environ["DB_PATH"])
con.row_factory = sqlite3.Row
cols = lambda t: [r["name"] for r in con.execute("PRAGMA table_info(%s)" % t)]
row = lambda pid: dict(con.execute("SELECT * FROM performance WHERE id=?", (pid,)).fetchone())

# ── database setup ────────────────────────────────────────────
check("migration: muzzle columns", {"muzzle_avg_velocity", "muzzle_std_dev", "muzzle_extreme_spread"} <= set(cols("performance")))
check("migration: score columns", {"score_text", "score_total", "use_score"} <= set(cols("performance")))
check("migration: chrono_shots table", "sm_idx" in cols("chrono_shots"))
ns["init_db"]()
check("init_db is idempotent", True)

# ── real ShotMarker archive vs the device's own screen ────────
sessions = ns["decode_tar"](os.path.join(FIX, "SM_export_Aug_27.tar"))
check("archive decodes to 3 strings", len(sessions) == 3, len(sessions))
c = [s for s in sessions if len(s["shots"]) == 22][0]
DEVICE_SCORES = ['7', '7', '9', 'X', '8', 'X', '10', '10', 'X', '10', '10', 'X', '10', '8', '10', '10', '10', 'X', '10', '9', '8', '9']
check("decoded scores match the ShotMarker screen", [s["score"] for s in c["shots"]] == DEVICE_SCORES)
check("sighters are labelled S1, S2", [s["label"] for s in c["shots"] if s["sighter"]] == ["S1", "S2"])
check("last shot is 9 at 1391 fps (as on the device)", c["shots"][-1]["score"] == "9" and c["shots"][-1]["v_fps"] == 1391.0)
check("timestamps run forward", all(a["ts"] < b["ts"] for a, b in zip(c["shots"], c["shots"][1:])))
for s in sessions:
    total, text = ns["compute_score"](s["shots"], s["face_id"])
    check("score text equals ShotMarker's (%s)" % s["group_text"], text == s["group_text"], text)

# ── scoring rules ─────────────────────────────────────────────
cs = ns["compute_score"]
mk = lambda *sc, sighters=0: [{"score": x, "sighter": i < sighters} for i, x in enumerate(sc)]
check("score: sighters out, X counts as 10", cs(mk("7", "7", "9", "X", "10", "X", sighters=2), "NRA_MR1") == (39, "39-2X"))
check("score: X is 6 on F-Class X-ring faces", cs(mk("X", "5"), "IFX600y") == (11, "11-1X"))
check("score: V counts 5 and is labelled V", cs(mk("V", "4"), "IF600y") == (9, "9-1V"))
check("score: no scores -> None", cs(mk("", None)) == (None, None))

# ── session edits: distance, face, use_score ──────────────────
pa = call(ns["create_performance"], {"lot_number": "S1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA"})
sid = pa["id"]
shots = [{"idx": i, "label": str(i), "score": sc, "sighter": i == 0, "x_mm": float(x), "y_mm": float(y), "v_fps": 1400.0}
         for i, (sc, x, y) in enumerate([("7", 5, 5), ("10", 0, 0), ("X", 30, 10), ("9", -20, 40), ("8", 10, -30)])]
call(ns["save_perf_shots"], {"shots": shots, "face_id": "NRA_MR1", "distance": 600, "dist_unit": "y"}, sid)
r = row(sid)
check("import stores score text/total and trusts it", (r["score_text"], r["score_total"], r["use_score"]) == ("37-1X", 37, 1), r)
lst = [x for x in call(ns["list_performance"]) if x["id"] == sid][0]
check("list includes the target face", lst["face_id"] == "NRA_MR1")
pn = call(ns["create_performance"], {"lot_number": "S1", "distance": 600, "distance_unit": "yd"})
call(ns["save_perf_shots"], {"shots": shots, "face_id": "NRA_MR1", "distance": 600, "dist_unit": "y", "use_score": False}, pn["id"])
check("adding with Use score unticked keeps the score but doesn't use it", (row(pn["id"])["score_text"], row(pn["id"])["use_score"]) == ("37-1X", 0))
g600 = r["group_size"]
check("group size saved at 600 yd", g600 and g600 > 0, g600)

body = dict(r); body.pop("id"); body.update(distance=300)
call(ns["update_performance"], body, sid)
r2 = row(sid)
sh = con.execute("SELECT distance, dist_unit, x_mm, x_moa FROM shotmarker_shots WHERE performance_id=? AND idx=2", (sid,)).fetchone()
check("distance 600->300 doubles the angular group", abs(r2["group_size"] - g600 * 2) < 0.03, (g600, r2["group_size"]))
check("distance change: shots synced, measured mm kept", sh["distance"] == 300 and sh["dist_unit"] == "y" and sh["x_mm"] == 30.0
      and abs(sh["x_moa"] - 30 / (0.29088822 * 300 * 0.9144)) < 0.001, dict(sh))
check("distance change alone leaves the score alone", r2["score_text"] == "37-1X" and r2["use_score"] == 1)

body = dict(r2); body.pop("id"); body.update(group_unit="Mil")
call(ns["update_performance"], body, sid)
check("group unit MOA->Mil recomputed", row(sid)["group_size"] < r2["group_size"] / 3)

body = dict(row(sid)); body.pop("id"); body.update(distance=100, group_size=9.99)
call(ns["update_performance"], body, sid)
check("a hand-typed group size is not overwritten", row(sid)["group_size"] == 9.99)
body = dict(row(sid)); body.pop("id"); body.update(notes="hello")
call(ns["update_performance"], body, sid)
check("unrelated edit leaves values alone", row(sid)["group_size"] == 9.99)

body = dict(row(sid)); body.pop("id"); body.update(distance_unit="m", use_score=False)
call(ns["update_performance"], body, sid)
check("unit change synced to shots", con.execute("SELECT dist_unit FROM shotmarker_shots WHERE performance_id=? AND idx=2", (sid,)).fetchone()[0] == "m")
check("use_score=false is saved", row(sid)["use_score"] == 0)

body = dict(row(sid)); body.pop("id"); body.update(face_id="NRA_MR31", use_score=False)
out = call(ns["update_performance"], body, sid)
faces = {x[0] for x in con.execute("SELECT DISTINCT face_id FROM shotmarker_shots WHERE performance_id=?", (sid,))}
check("face change applied to saved shots", faces == {"NRA_MR31"} and out["face_id"] == "NRA_MR31", faces)
check("face change keeps measured positions", con.execute("SELECT x_mm FROM shotmarker_shots WHERE performance_id=? AND idx=3", (sid,)).fetchone()[0] == -20.0)

body = dict(row(sid)); body.pop("id"); body.update(use_score=True)
call(ns["update_performance"], body, sid)
check("use_score can be turned back on", row(sid)["use_score"] == 1)
body = dict(row(sid)); body.pop("id"); body.update(use_score=False)
call(ns["update_performance"], body, sid)
call(ns["save_perf_shots"], {"shots": shots, "face_id": "NRA_MR1", "distance": 600, "dist_unit": "y"}, sid)
check("a fresh import trusts the score again", row(sid)["use_score"] == 1)

pn = call(ns["create_performance"], {"lot_number": "S2", "distance": 100})
body = dict(row(pn["id"])); body.pop("id"); body.update(face_id="NRA_MR1", distance=200)
call(ns["update_performance"], body, pn["id"])
check("session without shots: no score, no crash", row(pn["id"])["score_text"] is None)

call(ns["delete_perf_shots"], None, sid)
check("deleting shots clears the score", row(sid)["score_text"] is None)

pb = call(ns["create_performance"], {"lot_number": "S3", "distance": 600})
for i, sc in enumerate(("9", "X")):
    con.execute("INSERT INTO shotmarker_shots (performance_id, idx, score, sighter, face_id) VALUES (?,?,?,?,?)", (pb["id"], i, sc, 0, "NRA_MR1"))
con.commit()
ns["init_db"]()
check("startup backfills missing scores", row(pb["id"])["score_text"] == "19-1X")

# ── twist validation ──────────────────────────────────────────
good = call(ns["create_firearm"], {"name": "R1", "twist_rate": "1:8"})
check("firearm: 1:x twist accepted", good["twist_rate"] == "1:8")
r400 = ns["create_firearm"]  # request.json is still set from the last call; set it fresh
request.json = {"name": "R2", "twist_rate": "1-8"}
bad = r400()
check("firearm: other twist formats rejected (400)", isinstance(bad, tuple) and bad[1] == 400)

# ── Garmin chronograph ────────────────────────────────────────
class F:
    def __init__(self, data): self.data = data
    def read(self): return self.data

request.files = {"file": F(open(os.path.join(FIX, "garmin_sample.csv"), "rb").read())}
up = call(ns["chrono_upload"])
check("Garmin CSV parses (26 shots, dated 2026-08-15)", isinstance(up, dict) and len(up["shots"]) == 26 and up["date"] == "2026-08-15")
sp = [s["speed_fps"] for s in up["shots"]]
check("first/last speeds read correctly", sp[0] == 2623.3 and sp[-1] == 2601.3)
request.files = {"file": F(b"not,a,garmin\nfile")}
bad = ns["chrono_upload"]()
check("non-Garmin file rejected (400)", isinstance(bad, tuple) and bad[1] == 400)

# Garmin's xlsx export: one tab per session, 12-hour times with a narrow space before AM/PM
def make_xlsx(tabs):
    """A minimal .xlsx with inline-string cells, one sheet per (name, rows)."""
    import zipfile
    def colname(i): return chr(65 + i)
    b = io.BytesIO(); z = zipfile.ZipFile(b, "w")
    z.writestr("[Content_Types].xml", "<Types/>")
    z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        + "".join(f'<sheet name="{n}" sheetId="{i+1}" r:id="rId{i+1}"/>' for i, (n, _) in enumerate(tabs)) + "</sheets></workbook>")
    z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="rId{i+1}" Target="worksheets/sheet{i+1}.xml"/>' for i in range(len(tabs))) + "</Relationships>")
    for i, (_, rows) in enumerate(tabs):
        xml = "".join(f'<row r="{r+1}">' + "".join(f'<c r="{colname(c)}{r+1}" t="inlineStr"><is><t>{v}</t></is></c>'
                      for c, v in enumerate(row) if v != "") + "</row>" for r, row in enumerate(rows))
        z.writestr(f"xl/worksheets/sheet{i+1}.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + xml + "</sheetData></worksheet>")
    z.close(); return b.getvalue()

def tab(start, times, speeds):
    rows = [[f"Rifle session started at {start}"], ["#", "Speed (FPS)", "\u0394 AVG (FPS)", "KE (FT-LB)", "Power Factor (kgr\u22c5ft/s)", "Time"]]
    rows += [[str(i + 1), str(v), "", "", "", t] for i, (t, v) in enumerate(zip(times, speeds))]
    return rows + [[], ["AVERAGE SPEED", "2800"], ["DATE", f"December 19, 2026 at {start}\u202fPM"]]

xl = make_xlsx([("Rifle sessio_1", tab("12:31", ["12:31:51\u202fPM", "12:59:59\u202fPM", "1:02:03\u202fPM"], [2840.1, 2849.3, 2816.4])),
                ("Notes", [["just a note"]]),
                ("Rifle sessio_2", tab("11:58", ["11:58:01\u202fAM", "12:00:10\u202fPM"], [2791.0, 2756.3]))])
request.files = {"file": F(xl)}
gx = call(ns["chrono_upload"])
check("xlsx: one session per chronograph tab, other tabs skipped", isinstance(gx, dict) and [g["tab"] for g in gx["sessions"]] == ["Rifle sessio_1", "Rifle sessio_2"], gx)
g1 = gx["sessions"][0]
check("xlsx: 12-hour times become 24-hour (1:02 PM is 13:02)", [s["time"] for s in g1["shots"]] == ["12:31:51", "12:59:59", "13:02:03"], g1["shots"])
check("xlsx: 12 AM/PM edges", [s["time"] for s in gx["sessions"][1]["shots"]] == ["11:58:01", "12:00:10"] and ns["_clock24"]("12:05:01 AM") == "00:05:01")
check("xlsx: speeds and the 12-hour date read", g1["shots"][0]["speed_fps"] == 2840.1 and g1["date"] == "2026-12-19", g1)
request.files = {"file": F(b"PK\x03\x04 not really a zip")}
check("a broken xlsx is refused (400)", ns["chrono_upload"]()[1] == 400)

pc = call(ns["create_performance"], {"lot_number": "C1", "distance": 600})["id"]
sel = up["shots"][:22]
for k, s in enumerate(sel): s["sm_idx"] = k
call(ns["save_perf_chrono"], {"shots": sel}, pc)
r = row(pc)
check("muzzle stats are Garmin's (2610.3 / 15.2 / 54.1)", (r["muzzle_avg_velocity"], r["muzzle_std_dev"], r["muzzle_extreme_spread"]) == (2610.3, 15.2, 54.1), r)
check("chrono shots stored with their pairing", con.execute("SELECT COUNT(*), MIN(sm_idx), MAX(sm_idx) FROM chrono_shots WHERE performance_id=?", (pc,)).fetchone()[:] == (22, 0, 21))
check("GET returns the shots", len(call(ns["get_perf_chrono"], None, pc)) == 22)
call(ns["save_perf_chrono"], {"shots": up["shots"][:5]}, pc)
check("saving again replaces the shots", con.execute("SELECT COUNT(*) FROM chrono_shots WHERE performance_id=?", (pc,)).fetchone()[0] == 5)
r404 = ns["save_perf_chrono"](99999)
check("unknown session -> 404", isinstance(r404, tuple) and r404[1] == 404)
call(ns["delete_perf_chrono"], None, pc)
check("delete clears shots and muzzle stats", con.execute("SELECT COUNT(*) FROM chrono_shots WHERE performance_id=?", (pc,)).fetchone()[0] == 0 and row(pc)["muzzle_avg_velocity"] is None)
p2 = call(ns["create_performance"], {"lot_number": "L2", "muzzle_avg_velocity": 2700, "muzzle_std_dev": 8.5})
check("hand-typed muzzle values are saved", p2["muzzle_avg_velocity"] == 2700)
call(ns["save_perf_chrono"], {"shots": up["shots"][:3]}, p2["id"])
call(ns["delete_performance"], None, p2["id"])
check("deleting a session removes its chrono shots", con.execute("SELECT COUNT(*) FROM chrono_shots").fetchone()[0] == 0)

# ── inventory check / add stock ───────────────────────────────
call(ns["create_inventory"], {"category": "Primers", "name": "BR-2", "quantity": 100, "unit": "count"})
iss = call(ns["check_inventory"], {"primer": "BR-2", "rounds_made": 250, "bullet_type": "ELD-M"})
kinds = {(i["category"], i["status"]) for i in iss}
check("inventory check: short primers and missing bullets", kinds == {("Primers", "short"), ("Bullets", "missing")}, iss)
short = [i for i in iss if i["status"] == "short"][0]
check("shortfall is needed minus available", short["needed"] == 250 and short["available"] == 100 and short["shortfall"] == 150)
out = call(ns["add_inventory_stock"], {"amount": 200}, short["inventory_id"])
check("add stock changes only the quantity", out["quantity"] == 300 and out["name"] == "BR-2" and out["unit"] == "count")

# ── matches and courses of fire ───────────────────────────────
courses = call(ns["list_courses"])
nmc = [c for c in courses if c["name"] == "National Match Course"][0]
check("six courses are seeded", len(courses) == 6, len(courses))
check("National Match Course is 4 stages and 50 shots", len(nmc["stages"]) == 4 and sum(s["shots"] for s in nmc["stages"]) == 50)
check("Long Course has 40 shots at 600", [c for c in courses if c["name"].endswith("Long Course")][0]["stages"][-1]["shots"] == 40)
call(ns["init_db"])
check("seeding does not run twice", len(call(ns["list_courses"])) == 6)

request.method = "POST"
m1 = call(ns["create_match"], {"name": "Club match", "date": "2026-09-05", "location": "Home range",
                               "entry_type": "Service Rifle", "course_id": nmc["id"]})
check("a new match copies the course's stages", len(m1["stages"]) == 4 and m1["course_name"] == "National Match Course"
      and [s["shots"] for s in m1["stages"]] == [10, 10, 10, 20], m1)
check("a new match starts with no scores", all(s["score"] is None and s["x_count"] is None for s in m1["stages"]))

request.json = {"name": "x", "stages": [{"name": "SF", "shots": 10, "score": 101}]}
r = ns["create_match"]()
check("a score above 10 a shot is refused", isinstance(r, tuple) and r[1] == 400 and "score" in r[0]["error"], r)
request.json = {"name": "x", "stages": [{"name": "SF", "shots": 10, "score": 90, "x_count": 11}]}
r = ns["create_match"]()
check("an X count above the shot count is refused", isinstance(r, tuple) and r[1] == 400, r)
request.json = {"name": "", "stages": []}
check("a match needs a name", ns["create_match"]()[1] == 400)

pa = call(ns["create_performance"], {"lot_number": "M1", "distance": 200, "distance_unit": "yd", "date": "2026-09-05"})["id"]
pb = call(ns["create_performance"], {"lot_number": "M2", "distance": 600, "distance_unit": "yd", "date": "2026-09-05"})["id"]
con.execute("UPDATE performance SET score_text='95-3X', score_total=95 WHERE id=?", (pa,)); con.commit()
st = m1["stages"]
st[0].update(score=95, x_count=3, performance_id=pa)
st[3].update(score=188, x_count=6, performance_id=pb)
request.method = "PUT"
m1b = call(ns["update_match"], {"name": "Club match", "date": "2026-09-05", "course_id": nmc["id"],
                                "course_name": "National Match Course", "stages": st}, m1["id"])
check("scores and linked sessions are saved",
      [(s["score"], s["x_count"]) for s in m1b["stages"]] == [(95, 3), (None, None), (None, None), (188, 6)]
      and m1b["stages"][0]["lot_number"] == "M1" and m1b["stages"][0]["score_text"] == "95-3X", m1b["stages"][0])

request.method = "POST"
request.json = {"name": "Other", "stages": [{"name": "SF", "shots": 10, "performance_id": pa}]}
r = ns["create_match"]()
check("a session cannot be in two matches", isinstance(r, tuple) and r[1] == 409, r)
request.json = {"name": "Dup", "stages": [{"name": "A", "shots": 10, "performance_id": pa}, {"name": "B", "shots": 10, "performance_id": pa}]}
check("a session cannot fill two stages", ns["create_match"]()[1] == 400)

request.method = "PUT"
call(ns["update_course"], {"name": "National Match Course", "stages": [{"name": "Only", "distance": 100, "shots": 5}]}, nmc["id"])
check("editing a course leaves old matches alone", len(call(ns["list_matches"])[0]["stages"]) == 4)
request.method = "POST"
request.json = {"name": "National Match Course", "stages": []}
r = ns["create_course"]()
check("duplicate course names are refused", isinstance(r, tuple) and r[1] == 409, r)
request.json = {"name": "Bad", "stages": [{"name": "SF", "shots": 0}]}
check("a course stage needs shots", ns["create_course"]()[1] == 400)

call(ns["delete_performance"], None, pb)
stages_now = call(ns["list_matches"])[0]["stages"]
check("deleting a session unlinks it but keeps the score",
      len([s for s in stages_now if s["performance_id"]]) == 1 and stages_now[3]["score"] == 188 and stages_now[3]["performance_id"] is None)
call(ns["delete_course"], None, nmc["id"])
mm = call(ns["list_matches"])[0]
check("deleting a course keeps the match and its stages", mm["course_id"] is None and mm["course_name"] == "National Match Course" and len(mm["stages"]) == 4)
call(ns["delete_match"], None, m1["id"])
check("deleting a match deletes its stages", con.execute("SELECT COUNT(*) FROM match_stages").fetchone()[0] == 0)

# ── rounds fired per firearm (each firearm entry is a barrel) ──
request.method = "POST"
gid = call(ns["create_firearm"], {"name": "Rounds test AR", "barrel_length": 20, "start_rounds": 500, "life_rounds": 3000})["id"]
other = call(ns["create_firearm"], {"name": "Other rifle"})["id"]
fa = [f for f in call(ns["list_firearms"]) if f["id"] == gid][0]
check("a firearm keeps its starting rounds and expected life", fa["start_rounds"] == 500 and fa["life_rounds"] == 3000, fa)
check("a firearm with nothing fired shows its starting rounds", fa["rounds_total"] == 500, fa["rounds_total"])
s1 = call(ns["create_performance"], {"lot_number": "R1", "firearm_id": gid, "date": "2026-03-01", "num_shots": 20})["id"]
for i in range(30):          # 30 saved ShotMarker shots (some sighters) beat the typed 20
    con.execute("INSERT INTO shotmarker_shots (performance_id, idx, label, score, sighter) VALUES (?,?,?,?,?)", (s1, i, str(i), "10", 1 if i < 2 else 0))
con.commit()
s2 = call(ns["create_performance"], {"lot_number": "R2", "firearm_id": gid, "date": "2026-03-05", "num_shots": 10})["id"]
for i in range(26):          # 26 Garmin shots beat the 10 typed
    con.execute("INSERT INTO chrono_shots (performance_id, idx, speed_fps) VALUES (?,?,?)", (s2, i, 2600))
con.commit()
call(ns["create_performance"], {"lot_number": "R3", "firearm_id": other, "date": "2026-03-06", "num_shots": 99})
call(ns["create_performance"], {"lot_number": "R4", "firearm_id": gid, "date": "2026-03-07", "num_shots": 12})
info = ns["firearm_rounds"](gid)
check("a session counts its largest figure: typed, saved shots with sighters, or Garmin shots",
      info["sessions"] == 30 + 26 + 12, info["sessions"])
check("sessions on another rifle don't count, and the total includes the starting rounds", info["total"] == 500 + 68, info["total"])

mm = call(ns["create_match"], {"name": "Rounds match", "date": "2026-03-10", "firearm_id": gid,
          "stages": [{"name": "A", "shots": 10, "score": 95, "x_count": 2, "performance_id": None},
                     {"name": "B", "shots": 20, "score": 180, "x_count": 3, "performance_id": s1},
                     {"name": "C", "shots": 10, "score": None, "x_count": None, "performance_id": None}]})
info = ns["firearm_rounds"](gid)
check("a typed match stage counts; a linked or unscored one does not", info["matches"] == 10 and info["total"] == 500 + 68 + 10, info)

lg = call(ns["add_round_log"], {"date": "2026-02-01", "rounds": 100, "note": "load development"}, gid)
check("a logged entry adds to the total", lg["logged"] == 100 and lg["total"] == 678 and lg["log"][0]["note"] == "load development", lg)
request.json = {"rounds": 0}
check("a log entry needs at least one round", ns["add_round_log"](gid)[1] == 400)
request.json = {"rounds": 5, "date": "yesterday"}
check("a log entry needs a real date", ns["add_round_log"](gid)[1] == 400)
call(ns["delete_round_log"], None, lg["log"][0]["id"])
check("deleting a log entry takes it off the total", ns["firearm_rounds"](gid)["total"] == 578)

fl = {f["id"]: f for f in call(ns["list_firearms"])}
check("the firearms list carries each rifle's total", fl[gid]["rounds_total"] == 578 and fl[other]["rounds_total"] == 99, (fl[gid]["rounds_total"], fl[other]["rounds_total"]))

r = ns["delete_firearm"](gid)
check("a firearm with sessions can't be deleted, and says why", r[1] == 409 and "session" in r[0]["error"], r)
check("the refused delete keeps the firearm", con.execute("SELECT 1 FROM firearms WHERE id=?", (gid,)).fetchone())

request.method = "PUT"
up = call(ns["update_firearm"], {"name": "Rounds test AR", "start_rounds": 0, "life_rounds": 2500}, gid)
check("start rounds and life can be changed", up["life_rounds"] == 2500 and ns["firearm_rounds"](gid)["total"] == 78, ns["firearm_rounds"](gid))
request.json = {"name": "Bad", "life_rounds": -1}
check("expected life can't be negative", ns["update_firearm"](gid)[1] == 400)
request.json = {"name": "Bad", "start_rounds": -5}
check("starting rounds can't be negative", ns["update_firearm"](gid)[1] == 400)
request.json = {"name": "Bad", "start_rounds": "lots"}
check("starting rounds must be a number", ns["update_firearm"](gid)[1] == 400)
check("an unknown rifle is a 404", ns["firearm_rounds"](99999)[1] == 404)

request.method = "POST"
spare = call(ns["create_firearm"], {"name": "Spare upper"})["id"]
call(ns["add_round_log"], {"rounds": 5}, spare)
call(ns["delete_firearm"], None, spare)
check("deleting a rifle clears its round log", con.execute("SELECT COUNT(*) FROM round_log WHERE firearm_id=?", (spare,)).fetchone()[0] == 0)

# ── lands and jump ────────────────────────────────────────────
request.method = "POST"
lr = call(ns["create_firearm"], {"name": "Lands rifle"})["id"]
call(ns["create_inventory"], {"category": "Bullets", "name": "ELD-M", "brand": "Hornady", "unit": "count", "weight_grains": 140})
ll = call(ns["save_lands"], {"bullet_manufacturer": "Hornady", "bullet_type": "ELD-M", "bullet_weight": 140, "touch_cbto": 2.25, "touch_coal": 2.89}, lr)
check("a lands entry is saved and found in inventory", len(ll) == 1 and ll[0]["touch_cbto"] == 2.25 and ll[0]["in_inventory"], ll)
ll = call(ns["save_lands"], {"bullet_manufacturer": "hornady", "bullet_type": "eld-m", "bullet_weight": 140, "touch_cbto": 2.26}, lr)
check("the same bullet again replaces its entry (one per bullet)", len(ll) == 1 and ll[0]["touch_cbto"] == 2.26 and ll[0]["touch_coal"] is None, ll)
ll = call(ns["save_lands"], {"bullet_manufacturer": "Hornady", "bullet_type": "ELD-M", "bullet_weight": 147, "touch_cbto": 2.3}, lr)
check("another weight is another bullet", len(ll) == 2, ll)
ll = call(ns["save_lands"], {"bullet_manufacturer": "Berger", "bullet_type": "Hybrid", "touch_coal": 2.9}, lr)
check("a bullet missing from inventory is flagged", [e["in_inventory"] for e in ll if e["bullet_type"] == "Hybrid"] == [False], ll)
request.json = {"bullet_type": "X", "touch_cbto": None}
check("a lands entry needs a measurement", ns["save_lands"](lr)[1] == 400)
request.json = {"touch_cbto": 2.2}
check("a lands entry needs a bullet", ns["save_lands"](lr)[1] == 400)

call(ns["create_load"], {"lot_number": "J1", "bullet_manufacturer": "Hornady", "bullet_type": "ELD-M", "bullet_weight": 140, "base_to_ogive": 2.24})
call(ns["create_load"], {"lot_number": "J2", "bullet_manufacturer": "Hornady", "bullet_type": "ELD-M", "bullet_weight": 140})
pj = call(ns["create_performance"], {"lot_number": "J1", "firearm_id": lr})
jj = [p for p in call(ns["list_performance"]) if p["id"] == pj["id"]][0]["jump"]
check("a session shows its jump (touch CBTO - load BTO)", jj is not None and abs(jj - 0.02) < 1e-9, jj)
call(ns["create_performance"], {"lot_number": "J2", "firearm_id": lr})
pl = {p["lot_number"]: p for p in call(ns["list_performance"]) if p["firearm_id"] == lr}
check("no jump without the load's BTO", pl["J2"]["jump"] is None, pl["J2"])
check("no jump on a session with no rifle", all(p["jump"] is None for p in call(ns["list_performance"]) if not p["firearm_id"]))
inv147 = [e for e in call(ns["list_lands"], None, lr) if e["bullet_weight"] == 147][0]
check("the inventory flag checks weight (only the 140 gr is stocked)", not inv147["in_inventory"], inv147)
byw = {e["bullet_weight"]: e for e in call(ns["list_lands"], None, lr) if e["bullet_type"].lower() == "eld-m"}
check("each entry counts the loads that use its bullet (J1 and J2 are 140 gr)", byw[140]["loads"] == 2 and byw[147]["loads"] == 0, byw)

# A different maker is a different bullet, even with the same bullet name
call(ns["save_lands"], {"bullet_manufacturer": "Nosler", "bullet_type": "HPBT", "bullet_weight": 175, "touch_cbto": 2.4}, lr)
call(ns["create_load"], {"lot_number": "J3", "bullet_manufacturer": "Sierra", "bullet_type": "HPBT", "bullet_weight": 175, "base_to_ogive": 2.3})
call(ns["create_performance"], {"lot_number": "J3", "firearm_id": lr})
# A load with no weight could be the 140 or the 147: no guess
call(ns["create_load"], {"lot_number": "J4", "bullet_manufacturer": "Hornady", "bullet_type": "ELD-M", "base_to_ogive": 2.2})
call(ns["create_performance"], {"lot_number": "J4", "firearm_id": lr})
# A blank maker on the load still matches by bullet name
call(ns["create_load"], {"lot_number": "J5", "bullet_type": "Hornady ELD-M", "bullet_weight": 147, "base_to_ogive": 2.29})
call(ns["create_performance"], {"lot_number": "J5", "firearm_id": lr})
pl = {p["lot_number"]: p for p in call(ns["list_performance"]) if p["firearm_id"] == lr}
check("Sierra HPBT doesn't take Nosler HPBT's lands", pl["J3"]["jump"] is None and not pl["J3"]["jump_ambiguous"], pl["J3"])
check("a load that could be either weight shows no jump and is flagged", pl["J4"]["jump"] is None and pl["J4"]["jump_ambiguous"], pl["J4"])
check("maker typed into the bullet name still matches", pl["J5"]["jump"] is not None and abs(pl["J5"]["jump"] - 0.01) < 1e-9, pl["J5"])
check("spelling must match exactly", not ns["_same_bullet"]({"bullet_type": "ELD-M"}, {"bullet_type": "ELDM"}))

call(ns["delete_lands"], None, ll[0]["id"])

# ── cost: weighted average per inventory item, stamped on the load at build time ──
request.method = "POST"
cb = call(ns["create_inventory"], {"category": "Bullets", "name": "Cost bullet", "unit": "count", "quantity": 100, "avg_cost": 0.50})
cp = call(ns["create_inventory"], {"category": "Primers", "name": "Cost primer", "unit": "count", "quantity": 1000})
cw = call(ns["create_inventory"], {"category": "Powder", "name": "Cost powder", "unit": "lb", "quantity": 1, "avg_cost": 49.0})
cc = call(ns["create_inventory"], {"category": "Brass/Cases", "name": "Cost brass", "unit": "count", "quantity": 100, "avg_cost": 1.20})
check("a new item keeps the cost per unit entered", cb["avg_cost"] == 0.5 and cp["avg_cost"] is None, (cb["avg_cost"], cp["avg_cost"]))
r = call(ns["add_inventory_stock"], {"amount": 100, "price": 70}, cb["id"])
check("a purchase averages by quantity: 100 at 0.50 + 100 at 0.70 = 0.60", abs(r["avg_cost"] - 0.60) < 1e-9 and r["quantity"] == 200, r)
r = call(ns["add_inventory_stock"], {"amount": 50}, cb["id"])
check("stock added with no price leaves the cost alone", abs(r["avg_cost"] - 0.60) < 1e-9 and r["quantity"] == 250, r)
r = call(ns["add_inventory_stock"], {"amount": 1000, "price": 90}, cp["id"])
check("stock with no known cost takes the purchase price", abs(r["avg_cost"] - 0.09) < 1e-9, r)
request.json = {"amount": 5, "price": -1}
check("a negative price is refused", ns["add_inventory_stock"](cb["id"])[1] == 400)
request.json = {"category": "Bullets", "name": "X", "unit": "count", "avg_cost": "abc"}
check("a cost that isn't a number is refused", ns["create_inventory"]()[1] == 400)

load = {"bullet_type": "Cost bullet", "primer": "Cost primer", "powder_type": "Cost powder", "powder_weight": 42, "case_type": "Cost brass"}
cl = call(ns["create_load"], dict(load, lot_number="K1", rounds_made=20))
want = 0.60 + 0.09 + 42 / 7000 * 49
check("cost per round: bullet + primer + powder, brass off by default", abs(cl["cost_per_round"] - want) < 1e-4 and cl["cost_missing"] is None, (cl["cost_per_round"], want))
call(ns["add_inventory_stock"], {"amount": 250, "price": 250}, cb["id"])
avg_b = (230 * 0.60 + 250) / 480                     # building K1 used 20 of the 250 bullets
check("the stamped cost doesn't follow later purchases", abs(con.execute("SELECT cost_per_round FROM loads WHERE lot_number='K1'").fetchone()[0] - want) < 1e-4)
request.method = "PUT"
call(ns["update_load"], dict(load, lot_number="K1"), cl["id"])
check("editing a load keeps its stamped cost", abs(con.execute("SELECT cost_per_round FROM loads WHERE lot_number='K1'").fetchone()[0] - want) < 1e-4)
request.method = "POST"
call(ns["save_settings"], {"cost_brass": "1", "cost_powder": "0"})
cl = call(ns["create_load"], dict(load, lot_number="K2", primer="Unknown primer"))
check("settings choose the parts; a counted part with no cost is named", abs(cl["cost_per_round"] - (avg_b + 1.20)) < 1e-4 and cl["cost_missing"] == "Unknown primer", (cl["cost_per_round"], cl["cost_missing"]))
call(ns["save_settings"], {"cost_brass": "0", "cost_powder": "1"})
# Loads built before cost tracking: fill in once from today's averages, never touching a load that has a cost
con.execute("UPDATE loads SET cost_per_round=NULL, cost_missing=NULL WHERE lot_number='K1'")
con.execute("INSERT INTO loads (lot_number, bullet_type) VALUES ('K0', 'Nothing in stock')")
con.commit()
k2_before = con.execute("SELECT cost_per_round FROM loads WHERE lot_number='K2'").fetchone()[0]
bf = call(ns["backfill_load_costs"])
k1 = con.execute("SELECT cost_per_round, cost_missing FROM loads WHERE lot_number='K1'").fetchone()
check("backfill: a load with no cost gets one from today's averages", abs(k1[0] - (avg_b + 0.09 + 42 / 7000 * 49)) < 1e-4 and k1[1] is None, (tuple(k1), bf))
check("backfill: a load that already has a cost is left alone", con.execute("SELECT cost_per_round FROM loads WHERE lot_number='K2'").fetchone()[0] == k2_before)
check("backfill: a load with nothing to cost stays blank, and is counted", con.execute("SELECT cost_per_round FROM loads WHERE lot_number='K0'").fetchone()[0] is None and bf["left"] >= 1, bf)
check("backfill: running it again changes nothing", call(ns["backfill_load_costs"])["filled"] == 0)
# A bullet is found in inventory by weight and maker too: an 80 gr Match King is not a 77 gr one
call(ns["create_inventory"], {"category": "Bullets", "name": "Match King", "brand": "Sierra", "unit": "count", "quantity": 100, "weight_grains": 80, "avg_cost": 0.50})
smk = dict(lot_number="SMK77", bullet_manufacturer="Sierra", bullet_type="Match King", bullet_weight=77)
c77 = ns["_load_components"](con, smk, 1)[0]
c80 = ns["_load_components"](con, dict(smk, bullet_weight=80), 1)[0]
cno = ns["_load_components"](con, dict(smk, bullet_weight=None), 1)[0]
check("bullet lookup: 77 gr is not matched to 80 gr stock", c77["row"] is None, dict(c77["row"]) if c77["row"] else None)
check("bullet lookup: 80 gr is matched", c80["row"] is not None and c80["row"]["weight_grains"] == 80)
check("bullet lookup: no weight, one stock weight, is matched", cno["row"] is not None)
check("bullet lookup: another maker's Match King is not matched", ns["_load_components"](con, dict(smk, bullet_manufacturer="Nosler", bullet_weight=80), 1)[0]["row"] is None)
call(ns["create_inventory"], {"category": "Bullets", "name": "Match King", "brand": "Sierra", "unit": "count", "quantity": 100, "weight_grains": 77})
check("bullet lookup: no weight, two stock weights, is not guessed", ns["_load_components"](con, dict(smk, bullet_weight=None), 1)[0]["row"] is None)
# Recalculate all: replaces costs already stamped (here a wrong one), and clears a cost nothing backs any more
con.execute("INSERT INTO loads (lot_number, bullet_manufacturer, bullet_type, bullet_weight, cost_per_round) VALUES ('SMK77', 'Sierra', 'Match King', 77, 0.50)")
con.commit()
call(ns["backfill_load_costs"], {})
check("backfill without all leaves a stamped cost", con.execute("SELECT cost_per_round FROM loads WHERE lot_number='SMK77'").fetchone()[0] == 0.50)
bf = call(ns["backfill_load_costs"], {"all": True})
r77 = con.execute("SELECT cost_per_round, cost_missing FROM loads WHERE lot_number='SMK77'").fetchone()
check("recalculate all: the 77 gr load loses the 80 gr cost and names the bullet", r77[0] is None and r77[1] == "Match King", (tuple(r77), bf))
check("recalculate all: K2 keeps a cost", con.execute("SELECT cost_per_round FROM loads WHERE lot_number='K2'").fetchone()[0] is not None)
request.method = "PUT"
up = call(ns["update_inventory"], {"category": "Bullets", "name": "Cost bullet", "unit": "count", "quantity": 500}, cb["id"])
check("editing an item without a cost field keeps its cost", abs(up["avg_cost"] - avg_b) < 1e-9, up)
request.method = "POST"
check("deleting a lands entry", len(call(ns["list_lands"], None, lr)) == 3)

# ── re-scoring on another target face ─────────────────────────
import json, math, re as _re
FACES = ns["FACES"]
page = open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8").read()
check("the face tables load from static/faces.js: 61 faces, each named, with rings or shapes",
      len(FACES) == 61 and all(f.get("name") and (f.get("rings") or f.get("polys")) for f in FACES.values()), len(FACES))
check("the page loads faces.js and carries no copy of its own", '<script src="/static/faces.js"></script>' in page and "const SM_FACES={" not in page)
check("faces.js is the JS the page needs: it defines SM_FACES", open(os.path.join(ROOT, "static", "faces.js"), encoding="utf-8").read().count("const SM_FACES={") == 1)
check("every face lists its rings from the inside out", all([r["r"] for r in f["rings"]] == sorted(r["r"] for r in f["rings"]) for f in FACES.values()))
check("every ring value is X, V or a whole number", all(r["score"] in ("X", "V") or isinstance(r["score"], int) for f in FACES.values() for r in f["rings"]))

rs = ns["ring_score"]
mr1 = FACES["NRA_MR1"]
check("a shot whose bullet edge just touches the X ring is an X", rs(79.04, 0, 5.69, mr1) == "X" and rs(0, 0, 5.69, mr1) == "X")
check("a hair outside that is a 10", rs(79.06, 0, 5.69, mr1) == "10")
check("far outside every ring is a miss", rs(5000, 0, 5.69, mr1) == "0")
check("a shot with no position can't be scored", rs(None, 3, 5.69, mr1) is None)

# The rules below are the device's own (calc_shot_score in ShotMarker software 122d): strict "<" on the ring edge,
# the board's value outside every ring, and nothing off the board.
toy = {"rings": [{"r": 10, "score": "X"}, {"r": 20, "score": 9}], "board": {"w": 100, "h": 100, "score": 1}}
check("a shot exactly touching a ring's outside edge takes the lower value (the device uses <)",
      rs(11.99, 0, 4, toy) == "X" and rs(12.0, 0, 4, toy) == "9" and rs(21.99, 0, 4, toy) == "9" and rs(22.0, 0, 4, toy) == "1")
check("outside every ring but on the board scores the board's value", rs(30, 0, 4, toy) == "1" and rs(0, -45, 4, toy) == "1")
check("beyond the board edge plus the bullet radius it scores nothing", rs(52.0, 0, 4, toy) == "1" and rs(52.01, 0, 4, toy) == "0" and rs(0, 60, 4, toy) == "0")
check("a board worth nothing gives 0", rs(30, 0, 4, {**toy, "board": {"w": 100, "h": 100, "score": 0}}) == "0")
check("with no bullet size the device's 7.82 mm is assumed", rs(13.9, 0, None, toy) == "X" and rs(13.92, 0, None, toy) == "9")
fc600 = FACES["IF600y"]
check("on the F-Class face a hit outside the last ring but on the board scores 1, and off the board 0",
      rs(470, 0, 5.69, fc600) == "1" and rs(905, 0, 5.69, fc600) == "0", (fc600["board"], fc600["rings"][-1]))
check("every face carries its board and the value of its X or V",
      all(f.get("board", {}).get("w") and f["board"].get("h") and f.get("score") for f in FACES.values()))
bad_sp = [fid for fid, f in FACES.items() if len(f["score"]) > 1
          and ns["compute_score"]([{"score": f["score"][1], "sighter": 0}], fid)[0] != f["score"][0]]
check("what an X or V counts agrees with the device's definition on all 58 faces", not bad_sp, bad_sp)
check("an X counts 6 on the ICFRA 'IFX' faces and 10 on the NRA F-Class faces; a V counts 5",
      ns["compute_score"]([{"score": "X"}], "IFX600y")[0] == 6 and ns["compute_score"]([{"score": "X"}], "NRA_MR1FC")[0] == 10
      and ns["compute_score"]([{"score": "V"}], "IF600y")[0] == 5)
check("no face is excluded from re-scoring: FCSA MR and the two IBS faces only draw their polygon, it scores nothing",
      not [fid for fid, f in FACES.items() if f.get("rescore") is False])

# Circular faces must score exactly as before the shape support was added: compare with the plain ring-only rule
import random as _random
def ring_only(x, y, b, face):
    half = (b or 7.82) / 2.0
    bd = face.get("board") or {}
    if bd.get("w") and bd.get("h") and (abs(x) > bd["w"] / 2.0 + half or abs(y) > bd["h"] / 2.0 + half):
        return "0"
    d = (x * x + y * y) ** 0.5
    for r in sorted(face["rings"], key=lambda r: r["r"]):
        if d < r["r"] + half:
            return str(r["score"])
    return str(bd.get("score") or 0)
_rng, _diff = _random.Random(11), []
for fid, f in FACES.items():
    if f.get("polys"):
        continue
    rmax = max(r["r"] for r in f["rings"])
    for _ in range(300):
        b = _rng.choice([5.69, 7.82, 9.0, None])
        if _rng.random() < .5:
            x, y = _rng.uniform(-1.3 * rmax, 1.3 * rmax), _rng.uniform(-1.3 * rmax, 1.3 * rmax)
        else:                                                  # right at a ring edge
            r = _rng.choice(f["rings"])["r"] + _rng.uniform(-4, 4); a = _rng.uniform(0, 6.2832)
            x, y = r * math.cos(a), r * math.sin(a)
        if rs(x, y, b, f) != ring_only(x, y, b, f):
            _diff.append((fid, round(x, 2), round(y, 2), b))
check("the 58 circular faces score exactly as the plain ring rule (17,400 random shots, many at ring edges)", not _diff, _diff[:3])

# Faces scored with a shape: the Target Rifle D / F face (the device's current "TRD") and the older TRD
df = FACES["TRD"]
check("the device's TRD is Target Rifle D / F: no rings, one shape worth 1, no X or V", df["name"] == "Target Rifle D / F" and df["rings"] == []
      and [p["score"] for p in df["polys"]] == [1] and df["score"] == [1])
check("a hit inside the D/F outline scores 1, wherever inside", rs(0, 0, 5.69, df) == "1" and rs(300, -100, 5.69, df) == "1" and rs(0, 100, 5.69, df) == "1")
check("a shot whose bullet only reaches the outline's edge scores 1 (flat bottom edge at y = -155.3)",
      rs(0, -157, 5.69, df) == "1" and rs(0, -158.1, 5.69, df) == "1" and rs(0, -158.2, 5.69, df) == "0")
check("outside the outline, on the board, scores nothing; so does off the board",
      rs(0, -159, 5.69, df) == "0" and rs(340, -100, 5.69, df) == "0" and rs(0, 350, 5.69, df) == "0" and rs(700, 0, 5.69, df) == "0")
check("the bullet size decides how far from the edge still counts", rs(0, -159, 9.0, df) == "1" and rs(0, -159, 5.69, df) == "0")
od = FACES["TRD_OLD"]
check("the older TRD tests the V ring first, then its shapes in order (5, 4, 3)",
      [rs(0, 25, 5.69, od), rs(0, 70, 5.69, od), rs(0, -90, 5.69, od), rs(0, -200, 5.69, od), rs(0, 500, 5.69, od)] == ["V", "5", "4", "3", "0"],
      [rs(0, 25, 5.69, od), rs(0, 70, 5.69, od), rs(0, -90, 5.69, od), rs(0, -200, 5.69, od), rs(0, 500, 5.69, od)])
sq = {"rings": [], "board": {"w": 100, "h": 100, "score": 0}, "polys": [{"score": 3, "line": 0, "top": False, "pts": [[0, 0], [10, 0], [10, 10], [0, 10]]}]}
check("a shape is closed by an edge from its last point back to its first", rs(0, 5, 0.2, sq) == "3" and rs(-0.05, 5, 0.2, sq) == "3" and rs(-0.2, 5, 0.2, sq) == "0")
topq = {"rings": [{"r": 5, "score": 9}], "board": {"w": 100, "h": 100, "score": 0},
        "polys": [{"score": 7, "line": 0, "top": True, "pts": [[-2, -2], [2, -2], [2, 2], [-2, 2]]}, {"score": 1, "line": 0, "top": False, "pts": [[-20, -20], [20, -20], [20, 20], [-20, 20]]}]}
check("shapes marked top are tested before the rings, the others after", rs(0, 0, 1, topq) == "7" and rs(4, 0, 1, topq) == "9" and rs(15, 0, 1, topq) == "1")
check("a shape's line width widens what counts as touching it",
      rs(-3, 5, 0.2, {**sq, "polys": [{**sq["polys"][0], "line": 8}]}) == "3" and rs(-3, 5, 0.2, sq) == "0")

# Score text: a face with no X or V shows only the total, like the device
cs = ns["compute_score"]
check("Target Rifle D / F and ISSF C200 show a plain total", cs([{"score": "1"}, {"score": "1"}, {"score": "0"}], "TRD") == (2, "2")
      and cs([{"score": "10"}, {"score": "9"}], "ISSFC200") == (19, "19"))
check("faces with an X or V keep the 191-5X style", cs([{"score": "X"}, {"score": "9"}], "NRA_MR1") == (19, "19-1X") and cs([{"score": "V"}], "IF600y") == (5, "5-1V"))
check("the older TRD counts a V as 5 and keeps the V style", cs([{"score": "V"}, {"score": "4"}], "TRD_OLD") == (9, "9-1V"))
check("the position can be on either axis", rs(0, -79.04, 5.69, mr1) == "X" and rs(55.88, 55.88, 5.69, mr1) == "X" and rs(55.95, 55.95, 5.69, mr1) == "10")

mism = []
for sess in sessions:                       # the three real strings decoded from the ShotMarker export
    face_def = FACES[sess["face_id"]]
    for sh in sess["shots"]:
        if rs(sh["x_mm"], sh["y_mm"], sess["bullet_d_mm"], face_def) != str(sh["score"]):
            mism.append((sess["session_id"], sh["label"]))
check("re-scoring the real shots on their own face reproduces ShotMarker's scores exactly", not mism and sum(len(x["shots"]) for x in sessions) == 44, mism)

realC = [x for x in sessions if len(x["shots"]) == 22][0]
rp = call(ns["create_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA"})["id"]
request.method = "POST"
call(ns["save_perf_shots"], {"shots": realC["shots"], "face_id": "NRA_MR1", "distance": 600, "dist_unit": "y",
                             "bullet_d_mm": realC["bullet_d_mm"]}, rp)
r0 = row(rp)
check("an import records the face it was scored on and has no re-score", r0["orig_face"] == "NRA_MR1" and r0["rescore_text"] is None and r0["score_text"] == "191-5X", r0)
# Upload Sessions: a face picked before saving scores the shots again; a distance picked redoes their MOA
ro = call(ns["create_performance"], {"lot_number": "RS1", "distance": 300, "distance_unit": "yd", "group_unit": "MOA"})["id"]
call(ns["save_perf_shots"], {"shots": realC["shots"], "face_id": "NRA_MR1", "distance": 300, "dist_unit": "y", "bullet_d_mm": realC["bullet_d_mm"],
                             "face_override": "NRA_MR1FC", "resync": True, "use_score": False}, ro)
rr = row(ro)
check("upload: a face picked before saving re-scores, keeping the device score",
      rr["score_text"] == "191-5X" and rr["rescore_face"] == "NRA_MR1FC" and rr["rescore_total"] is not None and rr["use_score"] == 0, rr)
s0 = con.execute("SELECT x_mm, x_moa, distance FROM shotmarker_shots WHERE performance_id=? AND x_mm IS NOT NULL LIMIT 1", (ro,)).fetchone()
check("upload: a distance picked before saving redoes the shots' MOA", s0["distance"] == 300 and abs(s0["x_moa"] - s0["x_mm"] / (0.29088822 * 300 * 0.9144)) < 0.01, tuple(s0))

request.method = "PUT"
up = call(ns["update_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA", "face_id": "NRA_MR1FC"}, rp)
r1 = row(rp)
check("changing to a smaller face re-scores the shots and keeps the device score",
      r1["score_text"] == "191-5X" and r1["rescore_face"] == "NRA_MR1FC" and r1["rescore_total"] is not None and r1["rescore_total"] < 191, r1)
dev_scores = [x["score"] for x in realC["shots"]]
kept = [r["score"] for r in con.execute("SELECT score FROM shotmarker_shots WHERE performance_id=? ORDER BY idx", (rp,))]
check("each shot keeps ShotMarker's own score", kept == dev_scores)
rescored = [r["rescore"] for r in con.execute("SELECT rescore FROM shotmarker_shots WHERE performance_id=? ORDER BY idx", (rp,))]
check("each shot gets a re-score, and the smaller face is never kinder", all(x is not None for x in rescored)
      and sum(1 for a, b in zip(rescored, dev_scores) if (10 if a == "X" else int(a)) > (10 if b == "X" else int(b))) == 0)
check("the re-score keeps sighters out of the total", r1["rescore_text"] == ns["compute_score"](
      [{"score": a, "sighter": s["sighter"]} for a, s in zip(rescored, realC["shots"])], "NRA_MR1FC")[1], r1["rescore_text"])
check("the list carries the re-score", [x for x in call(ns["list_performance"]) if x["id"] == rp][0]["rescore_text"] == r1["rescore_text"])

call(ns["update_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA", "face_id": "NRA_MR1"}, rp)
r2 = row(rp)
check("changing back to the face it was imported on removes the re-score",
      r2["rescore_text"] is None and r2["rescore_total"] is None and r2["rescore_face"] is None
      and con.execute("SELECT COUNT(*) FROM shotmarker_shots WHERE performance_id=? AND rescore IS NOT NULL", (rp,)).fetchone()[0] == 0)

call(ns["update_performance"], {"lot_number": "RS1", "distance": 300, "distance_unit": "yd", "group_unit": "MOA"}, rp)
check("a distance change alone does not re-score", row(rp)["rescore_text"] is None)
call(ns["update_performance"], {"lot_number": "RS1", "distance": 300, "distance_unit": "yd", "group_unit": "MOA", "face_id": "NRA_MR1FC"}, rp)
check("a face change on a session at another distance re-scores", row(rp)["rescore_text"] is not None)
call(ns["save_perf_shots"], {"shots": realC["shots"], "face_id": "NRA_MR1", "distance": 600, "dist_unit": "y",
                             "bullet_d_mm": realC["bullet_d_mm"]}, rp)
check("importing again starts clean", row(rp)["rescore_text"] is None and row(rp)["orig_face"] == "NRA_MR1")
call(ns["update_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA", "face_id": "NOT_A_FACE"}, rp)
check("an unknown face is not scored", row(rp)["rescore_text"] is None)
call(ns["update_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA", "face_id": "IBS600BR"}, rp)
check("a face with a drawn polygon (IBS 600 BR) is scored from its rings like any other", row(rp)["rescore_text"] is not None and row(rp)["rescore_face"] == "IBS600BR", row(rp))
call(ns["update_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA", "face_id": "TRD"}, rp)
inside = sum(1 for r in con.execute("SELECT rescore FROM shotmarker_shots WHERE performance_id=? AND sighter=0", (rp,)) if r["rescore"] == "1")
check("a session moved onto Target Rifle D / F is re-scored: a plain total, one point per record shot inside the outline",
      row(rp)["rescore_face"] == "TRD" and row(rp)["rescore_total"] == inside and row(rp)["rescore_text"] == str(inside) and inside > 0, row(rp))
call(ns["update_performance"], {"lot_number": "RS1", "distance": 600, "distance_unit": "yd", "group_unit": "MOA", "face_id": "NRA_MR1FC"}, rp)
call(ns["delete_perf_shots"], None, rp)
check("deleting the shots clears the re-score too", row(rp)["rescore_text"] is None and row(rp)["orig_face"] is None)

# Sessions already switched off before this feature get re-scored once on their current face
op = call(ns["create_performance"], {"lot_number": "RS2", "distance": 600, "distance_unit": "yd"})["id"]
request.method = "POST"
call(ns["save_perf_shots"], {"shots": realC["shots"], "face_id": "NRA_MR1FC", "distance": 600, "dist_unit": "y",
                             "bullet_d_mm": realC["bullet_d_mm"]}, op)
con.execute("UPDATE performance SET use_score=0, orig_face=NULL, rescore_text=NULL, rescore_total=NULL, rescore_face=NULL WHERE id=?", (op,))
con.commit()
call(ns["init_db"])
ro = row(op)
check("an older session with its score switched off is re-scored on its current face", ro["orig_face"] == "?" and ro["rescore_text"] is not None and ro["rescore_face"] == "NRA_MR1FC", ro)
ok = call(ns["create_performance"], {"lot_number": "RS3", "distance": 600, "distance_unit": "yd"})["id"]
call(ns["save_perf_shots"], {"shots": realC["shots"], "face_id": "NRA_MR1", "distance": 600, "dist_unit": "y",
                             "bullet_d_mm": realC["bullet_d_mm"]}, ok)
con.execute("UPDATE performance SET orig_face=NULL WHERE id=?", (ok,)); con.commit()
call(ns["init_db"])
check("an older session with its score still on keeps its face as the original and no re-score", row(ok)["orig_face"] == "NRA_MR1" and row(ok)["rescore_text"] is None)

# ── rapid-fire timing: stage time limits and the time a string took ──
seed = {c[0]: {s["name"]: s.get("time_limit") for s in c[1]} for c in ns["DEFAULT_COURSES"]}
check("the seeded courses give rapid-fire sitting 60 s and rapid-fire prone 70 s, and slow-fire stages no limit",
      all(v.get("Rapid Fire Sitting") in (None, 60) and v.get("Rapid Fire Prone") in (None, 70) for v in seed.values())
      and seed["National Match Course"] == {"Slow Fire Standing": None, "Rapid Fire Sitting": 60, "Rapid Fire Prone": 70, "Slow Fire Prone": None}
      and seed["President's Rifle Course"]["Rapid Fire Prone"] == 70, seed["National Match Course"])
request.method = "POST"
tc = call(ns["create_course"], {"name": "Timing test", "stages": [
    {"name": "Rapid", "distance": 200, "shots": 10, "time_limit": 60}, {"name": "Slow", "distance": 600, "shots": 20},
    {"name": "Typed", "distance": 300, "shots": 10, "time_limit": "75"}]})
check("a course stage keeps its time limit, blank means none, and a typed number is read", [s["time_limit"] for s in tc["stages"]] == [60, None, 75], tc["stages"])
for raw, want in [("20 min", 1200), ("20m", 1200), ("1.5 min", 90), ("20:00", 1200), ("1:30", 90), ("90s", 90), (" 75 ", 75), (60.0, 60), ("", None)]:
    check(f"time limit {raw!r} reads as {want}", ns["_clean_time_limit"](raw, "S") == (want, None), ns["_clean_time_limit"](raw, "S"))
for raw in ["0", "0:00", "1:75", "20 hours", "0.01 min", "1.5", "abc", "-5", "min"]:
    check(f"time limit {raw!r} is refused", ns["_clean_time_limit"](raw, "S")[1] is not None, ns["_clean_time_limit"](raw, "S"))
request.json = {"name": "Bad limit", "stages": [{"name": "R", "shots": 10, "time_limit": 0}]}
check("a time limit of zero is refused", ns["create_course"]()[1] == 400)
request.json = {"name": "Bad limit 2", "stages": [{"name": "R", "shots": 10, "time_limit": "soon"}]}
check("a time limit that isn't a number is refused", ns["create_course"]()[1] == 400)
request.json = {"name": "Bad limit 3", "stages": [{"name": "R", "shots": 10, "time_limit": -5}]}
check("a negative time limit is refused", ns["create_course"]()[1] == 400)

tm = call(ns["create_match"], {"name": "Timing match", "date": "2026-10-01", "course_id": tc["id"]})
check("a match copies each stage's time limit from its course", [s["time_limit"] for s in tm["stages"]] == [60, None, 75], tm["stages"])
request.json = {"name": "x", "stages": [{"name": "R", "shots": 10, "time_limit": 0}]}
check("a match stage with a bad time limit is refused", ns["create_match"]()[1] == 400)

# Changing a course's time limit carries to matches entered on it; scores and shot counts stay as entered
request.method = "POST"
fc = call(ns["create_course"], {"name": "Follow course", "stages": [
    {"name": "Rapid", "distance": 200, "shots": 10, "time_limit": 60}, {"name": "Slow", "distance": 600, "shots": 20},
    {"name": "Rapid", "distance": 300, "shots": 10, "time_limit": 70}]})
fm = call(ns["create_match"], {"name": "Follow match", "date": "2026-10-02", "course_id": fc["id"]})
fm["stages"][0]["score"] = 95
request.method = "PUT"
call(ns["update_match"], {"name": "Follow match", "date": "2026-10-02", "course_id": fc["id"], "course_name": "Follow course", "stages": fm["stages"]}, fm["id"])
call(ns["update_course"], {"name": "Follow course", "stages": [
    {"name": "Rapid", "distance": 200, "shots": 10, "time_limit": "20 min"}, {"name": "Slow", "distance": 600, "shots": 20, "time_limit": 90},
    {"name": "Rapid", "distance": 300, "shots": 12}]}, fc["id"])
fm2 = [m for m in call(ns["list_matches"]) if m["id"] == fm["id"]][0]
check("editing a course's time limits updates its matches, pairing stages by name and distance, and a cleared limit clears",
      [s["time_limit"] for s in fm2["stages"]] == [1200, 90, None], fm2["stages"])
check("a course edit leaves the match's own scores and shot counts alone", fm2["stages"][0]["score"] == 95 and fm2["stages"][2]["shots"] == 10, fm2["stages"])
other = [m for m in call(ns["list_matches"]) if m["id"] == tm["id"]][0]
check("matches on other courses keep their limits", [s["time_limit"] for s in other["stages"]] == [60, None, 75], other["stages"])

ps = call(ns["create_performance"], {"lot_number": "T1", "distance": 200, "distance_unit": "yd", "date": "2026-10-01"})["id"]
for i, ts in enumerate([1000000, 1004000, 1010000, 1016500, 1030000]):   # first one is a sighter; the string is 1004000 -> 1030000
    con.execute("INSERT INTO shotmarker_shots (performance_id, idx, label, score, sighter, ts) VALUES (?,?,?,?,?,?)", (ps, i, str(i), "10", 1 if i == 0 else 0, ts))
con.commit()
row_ps = [x for x in call(ns["list_performance"]) if x["id"] == ps][0]
check("a session reports how long its record shots took, first to last, leaving the sighter out", row_ps["string_seconds"] == 26.0 and row_ps["stage_time_limit"] is None, row_ps["string_seconds"])
st_t = tm["stages"]
st_t[0]["performance_id"] = ps
request.method = "PUT"
call(ns["update_match"], {"name": "Timing match", "date": "2026-10-01", "course_id": tc["id"], "course_name": "Timing test", "stages": st_t}, tm["id"])
row_ps = [x for x in call(ns["list_performance"]) if x["id"] == ps][0]
check("a session linked to a stage shows that stage's limit", row_ps["stage_time_limit"] == 60 and row_ps["string_seconds"] == 26.0, row_ps)
ml = [m for m in call(ns["list_matches"]) if m["id"] == tm["id"]][0]
check("the match's stage carries the session's string time", ml["stages"][0]["string_seconds"] == 26.0 and ml["stages"][1]["string_seconds"] is None, ml["stages"][0])
empty = call(ns["create_performance"], {"lot_number": "T2"})["id"]
check("a session with no shots has no string time", [x for x in call(ns["list_performance"]) if x["id"] == empty][0]["string_seconds"] is None)

# Rapid fire is two strings with a magazine change between: a gap over STRING_GAP_S starts a new string, each timed on its own
ps2 = call(ns["create_performance"], {"lot_number": "T3", "distance": 300, "distance_unit": "yd", "date": "2026-10-01"})["id"]
for i, ts in enumerate([0, 3000, 6000, 9000, 12000, 52000, 55000, 58000, 61000, 64000]):
    con.execute("INSERT INTO shotmarker_shots (performance_id, idx, label, score, sighter, ts) VALUES (?,?,?,?,?,?)", (ps2, i, str(i), "10", 0, ts))
con.commit()
row_ps2 = [x for x in call(ns["list_performance"]) if x["id"] == ps2][0]
check("a session not on a timed stage has no per-string times", row_ps2["string_times"] is None and row_ps2["string_seconds"] == 64.0, row_ps2)
st_t[2]["performance_id"] = ps2
request.method = "PUT"
call(ns["update_match"], {"name": "Timing match", "date": "2026-10-01", "course_id": tc["id"], "course_name": "Timing test", "stages": st_t}, tm["id"])
pt = {x["id"]: x for x in call(ns["list_performance"])}
check("on a timed stage the long gap splits the string, each timed first to last", pt[ps2]["string_times"] == [12.0, 12.0] and pt[ps]["string_times"] == [26.0], (pt[ps2]["string_times"], pt[ps]["string_times"]))
ml = [m for m in call(ns["list_matches"]) if m["id"] == tm["id"]][0]
shots_ps2 = call(ns["get_perf_shots"], None, ps2)
check("on a timed stage each record shot says which string it is in", [x["string"] for x in shots_ps2] == [0] * 5 + [1] * 5, [x.get("string") for x in shots_ps2])
ps3 = call(ns["create_performance"], {"lot_number": "T4", "distance": 300, "distance_unit": "yd", "date": "2026-10-01"})["id"]
con.execute("INSERT INTO shotmarker_shots (performance_id, idx, label, score, sighter, ts) VALUES (?,?,?,?,?,?)", (ps3, 0, "0", "10", 0, 5000))
con.commit()
check("a session not on a timed stage numbers no strings", all("string" not in x for x in call(ns["get_perf_shots"], None, ps3)))
# Slow fire has a 20 minute limit too, with a shot every 30 s or so: that is one string, not twenty
request.method = "POST"
sc = call(ns["create_course"], {"name": "Slow course", "stages": [{"name": "Slow Fire Prone", "distance": 600, "shots": 20, "time_limit": "20 min"}]})
sm = call(ns["create_match"], {"name": "Slow match", "date": "2026-10-03", "course_id": sc["id"]})
ps4 = call(ns["create_performance"], {"lot_number": "T5", "distance": 600, "distance_unit": "yd", "date": "2026-10-03"})["id"]
t = 0
for i, gap in enumerate([0] + [28, 31, 45, 36, 52, 29, 33, 41, 38, 27, 60, 35, 30, 44, 39, 32, 47, 34, 150]):
    t += gap * 1000
    con.execute("INSERT INTO shotmarker_shots (performance_id, idx, label, score, sighter, ts) VALUES (?,?,?,?,?,?)", (ps4, i, str(i), "10", 0, t))
con.commit()
sm["stages"][0]["performance_id"] = ps4
request.method = "PUT"
call(ns["update_match"], {"name": "Slow match", "date": "2026-10-03", "course_id": sc["id"], "course_name": "Slow course", "stages": sm["stages"]}, sm["id"])
slow_row = [x for x in call(ns["list_performance"]) if x["id"] == ps4][0]
check("slow fire with long gaps is one string, even with a long pause in it", len(slow_row["string_times"]) == 1 and slow_row["string_times"][0] > 700, slow_row["string_times"])
check("and its shots all carry string 0", {x["string"] for x in call(ns["get_perf_shots"], None, ps4)} == {0})
check("the match's stage carries the per-string times", ml["stages"][2]["string_times"] == [12.0, 12.0] and ml["stages"][1]["string_times"] is None, ml["stages"][2])

# One-time fill for data that predates limits; it must not undo a limit you clear later
con.execute("INSERT INTO courses (name, stages) VALUES (?,?)", ("Old course", json.dumps([{"name": "Rapid Fire Prone", "distance": 300, "distance_unit": "yd", "shots": 10},
                                                                                     {"name": "Slow Fire Prone", "distance": 600, "distance_unit": "yd", "shots": 20}])))
con.execute("INSERT INTO matches (name, date) VALUES ('Old match', '2026-01-01')")
mid_old = con.execute("SELECT id FROM matches WHERE name='Old match'").fetchone()[0]
con.execute("INSERT INTO match_stages (match_id, idx, name, shots, score) VALUES (?,?,?,?,?)", (mid_old, 0, "Rapid Fire Sitting", 10, 90))
con.execute("INSERT INTO match_stages (match_id, idx, name, shots, score) VALUES (?,?,?,?,?)", (mid_old, 1, "Slow Fire Prone", 20, 190))
con.execute("DELETE FROM settings WHERE key='rapid_times_seeded'")
con.commit()
call(ns["init_db"])
oc = [c for c in call(ns["list_courses"]) if c["name"] == "Old course"][0]
check("older courses get the usual rapid-fire limit once, slow-fire stays blank", [s.get("time_limit") for s in oc["stages"]] == [70, None], oc["stages"])
olds = [(r["name"], r["time_limit"]) for r in con.execute("SELECT name, time_limit FROM match_stages WHERE match_id=? ORDER BY idx", (mid_old,))]
check("older match stages get it too", olds == [("Rapid Fire Sitting", 60), ("Slow Fire Prone", None)], olds)
request.method = "PUT"
call(ns["update_course"], {"name": "Old course", "stages": [{"name": "Rapid Fire Prone", "distance": 300, "shots": 10}]}, oc["id"])
call(ns["init_db"])
check("a limit you cleared stays cleared on the next start", [c for c in call(ns["list_courses"]) if c["name"] == "Old course"][0]["stages"][0].get("time_limit") is None)

# ShotMarker upload says which strings are already saved, so a multi-import can grey them out
class FS(F):
    def save(self, path): open(path, "wb").write(self.data)
request.files = {"file": FS(open(os.path.join(FIX, "SM_export_Aug_27.tar"), "rb").read())}
up1 = call(ns["shotmarker_upload"])
k = next(i for i, x in enumerate(up1) if x["saved"] is None)
last = up1[k]
ps = call(ns["create_performance"], {"lot_number": "SAVED1", "distance": last["distance"]})["id"]
half = len(last["shots"]) // 2
call(ns["save_perf_shots"], {"shots": last["shots"][:half], "face_id": last["face_id"], "distance": last["distance"]}, ps)
up2 = call(ns["shotmarker_upload"])
sv = up2[k]["saved"]
check("a string split between loads: part saved, with its session", sv and sv["shots"] == half and not sv["all"] and [x["lot_number"] for x in sv["sessions"]] == ["SAVED1"], sv)
check("each shot says whether it is saved", [x["saved"] for x in up2[k]["shots"]] == [True] * half + [False] * (len(last["shots"]) - half))
ps2 = call(ns["create_performance"], {"lot_number": "SAVED2", "distance": last["distance"]})["id"]
call(ns["save_perf_shots"], {"shots": last["shots"][half:], "face_id": last["face_id"], "distance": last["distance"]}, ps2)
sv = call(ns["shotmarker_upload"])[k]["saved"]
check("both halves saved: the whole string is, in two sessions", sv["all"] and [x["lot_number"] for x in sv["sessions"]] == ["SAVED1", "SAVED2"], sv)
check("the other strings keep their own status", [x["saved"] for i, x in enumerate(up2) if i != k] == [x["saved"] for i, x in enumerate(up1) if i != k])

# The Help page reads the same manual GitHub shows
real_response, ns["Response"] = ns["Response"], lambda body, **k: body
mt = ns["user_manual"]()
ns["Response"] = real_response
check("the user manual is served from docs/", isinstance(mt, str) and mt.startswith("# Reloading Log user manual"), str(mt)[:60])

# ── Duplicate lot numbers and CSV re-import ──────────────
call(ns["create_load"], {"lot_number": "DUP1"})
request.json = {"lot_number": "DUP1"}; r = ns["create_load"]()
check("a second load with a lot number already used is refused, not a crash", isinstance(r, tuple) and r[1] == 409 and "DUP1" in r[0]["error"], r)
other = call(ns["create_load"], {"lot_number": "DUP2"})
request.json = dict(other, lot_number="DUP1"); r = ns["update_load"](other["id"])
check("renaming a load to a used lot number is refused, not a crash", isinstance(r, tuple) and r[1] == 409, r)
class _F:
    def __init__(self, b): self.stream = io.BytesIO(b)
request.files = {"file": _F(("\ufefflot_number,cartridge\nDUP1,6.5 CM\nCSV9,6.5 CM\n").encode("utf-8"))}
r = call(ns["import_csv"])
check("CSV import: an Excel CSV (byte-order mark) reads its first column, and a used lot is skipped",
      r == {"imported": 1, "skipped": 1} and con.execute("SELECT cartridge FROM loads WHERE lot_number='CSV9'").fetchone()[0] == "6.5 CM", r)
request.files = {"file": _F("lot_number\n\xe9\n".encode("latin-1"))}
r = ns["import_csv"]()
check("CSV import: a file that isn't UTF-8 gets a clear 400", isinstance(r, tuple) and r[1] == 400, r)
request.files = {}

# ── printed targets ───────────────────────────────────────────
TL = ns["target_layout"]
L = TL(FACES["NRA_SR"], 0.5, True, 0.308, "letter")
dia = [round(2 * rg["r"] / 25.4, 2) for rg in L["rings"][:4]]
check("target: SR at 100 yd with NRA reduction prints the official SR-1 rings", dia == [1.35, 3.35, 6.35, 9.35] and "error" not in L, dia)
dia = [round(2 * rg["r"] / 25.4, 2) for rg in TL(FACES["NRA_SR"], 0.5, False, 0.308, "letter")["rings"][:3]]
check("target: without the reduction it's a straight half size", dia == [1.5, 3.5, 6.5], dia)
dia = [round(2 * rg["r"] / 25.4, 2) for rg in TL(FACES["NRA_SR"], 1.0, True, 0.308, "letter")["rings"][:3]]
check("target: full size is never reduced", dia == [3.0, 7.0, 13.0], dia)
check("target: a black too big for the paper is refused", "doesn't fit" in TL(FACES["NRA_MR1"], 1.0, False, 0.308, "letter").get("error", ""))
check("target: it fits on bigger paper once it's small enough", "error" not in TL(FACES["NRA_MR1"], 100 / 600, True, 0.308, "letter"))
TE = lambda f, sc, nra, cal=0.308: ns["target_equivalent"](TL(FACES[f], sc, nra, cal, "tabloid")["rings"])
check("target: NRA/CMP equivalents found from the rings", [TE("NRA_SR", 0.5, True), TE("NRA_MR1", 100 / 600, True), TE("NRA_MR63", 2 / 3, True), TE("NRA_SR", 1, True)]
      == ["SR-1", "MR-31", "MR-52", "SR"], [TE("NRA_SR", 0.5, True), TE("NRA_MR1", 100 / 600, True)])
check("target: no equivalent without the reduction, with a small bullet, or for ShotMarker's scaled variants",
      [TE("NRA_SR", 0.5, False), TE("NRA_SR", 0.5, True, 0.224), TE("NRA_MR1", 2 / 3, False)] == [None, None, None])
gf = ns["get_face"]("NRA_SR@0.5r0.308")
check("faces: a printed target's scaled face matches SR-1, the same as the page's", gf and [round(2 * r["r"] / 25.4, 2) for r in gf["rings"][:3]] == [1.35, 3.35, 6.35]
      and ns["get_face"]("NRA_SR@0.5")["rings"][0]["r"] == 19.05 and ns["get_face"]("NRA_SR@x") is None and ns["get_face"]("TRD@0.5") is None, gf and gf["rings"][:2])
# ── factory ammo ──────────────────────────────────────────────
f1 = call(ns["create_load"], {"kind": "factory", "maker": "Federal", "product": "Gold Medal Match", "box_lot": "2245A19",
                              "cartridge": ".223 Rem", "bullet_weight": 77, "rounds_made": 20, "box_price": 32.99})
f2 = call(ns["create_load"], {"kind": "factory", "maker": "Hornady", "product": "Match", "rounds_made": 20})
check("factory: lots are numbered F-0001, F-0002 apart from handloads", f1["lot_number"].startswith("F-") and int(f2["lot_number"][2:]) == int(f1["lot_number"][2:]) + 1, (f1["lot_number"], f2["lot_number"]))
check("factory: cost per round is the box price over the rounds", abs(f1["cost_per_round"] - 1.6495) < 1e-4 and f2["cost_per_round"] is None, f1["cost_per_round"])
r = call(ns["update_load"], dict(f1, box_price=40), f1["id"])
check("factory: a changed box price changes the cost per round", abs(r["cost_per_round"] - 2.0) < 1e-9, r["cost_per_round"])
request.args = {"kind": "factory"}; fk = ns["list_loads"]()
request.args = {"kind": "hand"}; hk = ns["list_loads"]()
request.args = {}
check("factory: the Kind filter splits factory lots from handloads", {x["kind"] for x in fk} == {"factory"} and all(x["kind"] != "factory" for x in hk) and len(hk) > 0)
# ── paper target photos kept with their session ───────────────
import base64
pp = call(ns["create_performance"], {"lot_number": "PHOTO", "distance": 100, "distance_unit": "yd"})
jpg = b"\xff\xd8\xff\xe0fake-jpeg-body\xff\xd9"
r = call(ns["save_paper_photo"], {"image": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(), "px_per_mm": 6,
                                  "center": [640, 820], "size": [1280, 1640]}, pp["id"])
info = call(ns["paper_photo_info"], None, pp["id"])["photo"]
ns["Response"] = lambda body, **k: body
got = ns["paper_photo"](pp["id"])
ns["Response"] = real_response
check("photo: kept with the session, with its scale and aim point", r.get("ok") and got == jpg and info["px_per_mm"] == 6 and info["center"] == [640, 820], (r, info))
request.json = {"image": "data:image/png;base64,iVBORw0KGgo=", "px_per_mm": 6, "center": [1, 1], "size": [2, 2]}
r = ns["save_paper_photo"](pp["id"])
check("photo: only a JPEG is kept", isinstance(r, tuple) and r[1] == 400, r)
call(ns["delete_performance"], None, pp["id"])
check("photo: deleting the session deletes its photo", call(ns["paper_photo_info"], None, pp["id"])["photo"] is None)
request.args = {"face": "TRD", "dist": "100", "fdist": "100"}
r = ns["target_pdf"]()
check("target: a face drawn with shapes, not rings, is refused", isinstance(r, tuple) and r[1] == 400, r)
request.args = {"face": "NRA_SR", "dist": "abc", "fdist": "200"}
r = ns["target_pdf"]()
check("target: a distance that isn't a number gets a 400", isinstance(r, tuple) and r[1] == 400, r)
request.args = {"face": "NRA_SR", "dist": "100", "fdist": "200", "paper": "napkin"}
r = ns["target_pdf"]()
check("target: an unknown paper size gets a 400", isinstance(r, tuple) and r[1] == 400, r)
request.args = {}

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d/%d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
