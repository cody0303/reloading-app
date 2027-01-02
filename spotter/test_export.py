"""The ShotMarker-style export, checked with the reloading app's own decoder and upload endpoint: python test_export.py
(run from a checkout of the reloading app; the checks that need the app are skipped without it)."""
import io, os, sys, tempfile, time
from sm_export import build_tar

results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)) if not cond and extra != "" else ""))

base = int(time.time() * 1000)
def shot(n, x, y, score, sighter=False):
    return {"n": n, "x_mm": x, "y_mm": y, "score": score, "sighter": sighter, "auto": True, "ts": base + n}
doc = {"source": "spotter", "id": "t1", "name": "Morning 1", "ts_ms": base, "face_id": "NRA_MR31", "face_name": "MR-31 (100)",
       "bullet_mm": 5.69, "distance": 100.0, "dist_unit": "y", "total": 29, "xs": 1, "counted": 3,
       "shots": [shot(1, 30.5, -20.1, "7", True), shot(2, 0.4, -0.2, "X"), shot(3, 8.0, 5.5, "10"), shot(4, -12.3, 14.9, "9")]}
doc2 = {**doc, "id": "t2", "name": "Morning 2", "ts_ms": base + 5000, "distance": 50.0, "dist_unit": "m",
        "shots": [{**s, "ts": s["ts"] + 5000} for s in doc["shots"]]}
tar = build_tar([doc, doc2])

root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if not os.path.exists(os.path.join(root, "sm_decode.py")):
    print("SKIP: no reloading app beside this folder"); sys.exit(0)
sys.path.insert(0, root)
from sm_decode import decode_tar
p = os.path.join(tempfile.mkdtemp(), "x.tar"); open(p, "wb").write(tar)
ss = decode_tar(p)
check("two strings come out", len(ss) == 2, len(ss))
a = next(s for s in ss if s["name"] == "Morning 1")
check("face, distance, bullet", (a["face_id"], a["distance"], a["dist_unit"], a["bullet_d_mm"]) == ("NRA_MR31", 100.0, "y", 5.69), a)
check("every shot, in order, in mm", [(s["x_mm"], s["y_mm"]) for s in a["shots"]] == [(30.5, -20.1), (0.4, -0.2), (8.0, 5.5), (-12.3, 14.9)], a["shots"])
check("sighter flagged", [s["sighter"] for s in a["shots"]] == [True, False, False, False])
check("labels and scores", [(s["label"], s["score"]) for s in a["shots"]] == [("S1", "7"), ("1", "X"), ("2", "10"), ("3", "9")], [(s["label"], s["score"]) for s in a["shots"]])
check("unique timestamps", len({s["ts"] for s in ss[0]["shots"] + ss[1]["shots"]}) == 8)
check("the second string is in meters", next(s for s in ss if s["name"] == "Morning 2")["dist_unit"] == "m")

try:
    os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
    import app as main_app
except Exception as e:
    print("SKIP the upload check:", e); print("\n%d/%d passed" % (sum(results), len(results))); sys.exit(0 if all(results) else 1)
r = main_app.app.test_client().post("/api/shotmarker/upload", data={"file": (io.BytesIO(tar), "spotter-export.tar")})
check("the app's upload endpoint accepts it", r.status_code == 200 and len(r.json) == 2, (r.status_code, r.get_data()[:200]))
up = next(s for s in r.json if s["name"] == "Morning 1")
check("the app sees the shots, unsaved", len(up["shots"]) == 4 and not up.get("saved"), up.get("saved"))
print("\n%d/%d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
