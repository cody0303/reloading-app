"""The service end to end on simulated stills, without the camera thread: python test_server.py"""
import io, json, os, sys, tempfile
import numpy as np
from server import Spotter, make_app, MAX_W
from simulate import Scene
from faces import FACES

results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)) if not cond and extra != "" else ""), flush=True)

sc = Scene(FACES["NRA_MR31"], seed=3, wind=1.0, light=0.1)
sc.shoot(12, 20); sc.shoot(-30, 8)                       # holes from an earlier string
sp = Spotter(tempfile.mkdtemp())
c = make_app(sp).test_client()
k = min(1.0, MAX_W / sc.w)
rng = np.random.default_rng(5)
points = [[x * k + rng.uniform(-6, 6), y * k + rng.uniform(-6, 6)] for x, y in sc.points]     # a finger isn't exact
sp.step(sc.jpeg())                                        # the page shows a picture before the taps

check("starts in setup", c.get("/api/state").json["phase"] == "setup")
check("lists the faces", any(f["key"] == "NRA_MR31" for f in c.get("/api/faces").json))
found = c.post("/api/find")
pts = found.json.get("points") if found.status_code == 200 else None
check("finds the black without taps", pts is not None and max(np.hypot(a[0] - b[0] * k, a[1] - b[1] * k) for a, b in zip(pts, sc.points)) < 0.05 * MAX_W, found.json)
check("setup needs four taps", c.post("/api/setup", json={"face": "NRA_MR31", "points": points[:3]}).status_code == 400)
check("setup needs a real face", c.post("/api/setup", json={"face": "nope", "points": points}).status_code == 400)
check("taps in a line are refused", c.post("/api/setup", json={"face": "NRA_MR31", "points": [[0, 0], [1, 1], [2, 2], [3, 3]]}).status_code == 400)
check("setup accepted", c.post("/api/setup", json={"face": "NRA_MR31", "points": points, "bullet_mm": 5.69, "distance": 100, "dist_unit": "y"}).status_code == 200)

check("taps snapped onto the target", sp.plane is not None and sp.ref_frames != [])
for _ in range(4):
    sp.step(sc.jpeg())
st = c.get("/api/state").json
check("reference taken, now live", st["phase"] == "live" and c.get("/api/view.jpg").status_code == 200, st["phase"])
check("the camera frame is served", c.get("/api/frame.jpg").mimetype == "image/jpeg")

truth = [(0, 0), (20, -15), (-45, 30)]                   # a 10-ring-area shot, and two more
for x, y in truth:
    sc.shoot(x, y)
    for _ in range(4):
        sp.step(sc.jpeg())
st = c.get("/api/state").json
found = [(s["x"], s["y"]) for s in st["shots"]]
check("every new hole found, old ones not", len(found) == 3, found)
check("positions within 1.5 mm", all(min(np.hypot(fx - x, fy - y) for fx, fy in found) < 1.5 for x, y in truth), found)
check("scored on the face", [s["score"] for s in st["shots"]] != [] and st["shots"][0]["score"] in ("X", "10", "9", "8", "7", "6", "5", "4", "3"), st["shots"][:1])
check("total adds up", st["total"] > 0 and st["counted"] == 3, st)

check("add a shot by hand", c.post("/api/shots", json={"x": 40, "y": 40}).status_code == 200 and len(c.get("/api/state").json["shots"]) == 4)
sid = c.get("/api/state").json["shots"][-1]["id"]
c.patch(f"/api/shots/{sid}", json={"sighter": True})
st = c.get("/api/state").json
check("a sighter isn't counted", st["shots"][-1]["sighter"] and st["counted"] == 3, st["counted"])
check("delete a shot", c.delete(f"/api/shots/{sid}").status_code == 200 and len(c.get("/api/state").json["shots"]) == 3)
check("a missing shot is a 404", c.delete("/api/shots/999").status_code == 404)

for _ in range(3):
    sp.step(sc.jpeg())                                    # the same target again: nothing new
check("no repeats on later looks", len(c.get("/api/state").json["shots"]) == 3)

check("nothing to export before a save", c.get("/api/export.tar").status_code == 404)
doc = c.post("/api/save", json={"name": "Test"}).json
check("save writes the string", os.path.exists(os.path.join(sp.data_dir, "strings", doc["id"] + ".json")) and doc["counted"] == 3)
check("saved strings are listed and downloadable", c.get("/api/strings").json[0]["id"] == doc["id"] and c.get(f"/api/strings/{doc['id']}.json").json["shots"][0]["x_mm"] is not None)
import tarfile
tf = tarfile.open(fileobj=io.BytesIO(c.get("/api/export.tar").data))
check("the export is a tar with archive.txt and the string", "archive.txt" in tf.getnames() and any(n.startswith("string-") for n in tf.getnames()), tf.getnames())
check("a single string exports too", c.get(f"/api/strings/{doc['id']}.tar").status_code == 200)
check("string ids can't climb out of the folder", c.get("/api/strings/..%2F..%2Fetc.json").status_code == 404)
c.post("/api/new"); check("new string clears the shots", c.get("/api/state").json["shots"] == [])
print("\n%d/%d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
