"""The spotter service, for a phone or any small computer beside the target.

It takes a still from the camera every couple of seconds, finds new bullet holes (detect.py), scores them on the
chosen face (faces.py) and serves a page for any phone or tablet on the same Wi-Fi.

  python server.py --camera http://127.0.0.1:8080/shot.jpg      # the IP Webcam app on the same phone
  python server.py --folder stills/                              # replays saved stills, for trying it at home
  python server.py --sim NRA_MR31                                # made-up stills, to try the page with no camera
"""
import argparse, datetime, io, json, math, os, subprocess, threading, time, urllib.request
import numpy as np
from PIL import Image, ImageOps
from flask import Flask, abort, jsonify, request, send_from_directory, Response

from detect import Detector, Plane, find_black, refine_points
from faces import FACES, black_r, score as ring_score
from sm_export import build_tar

MAX_W = 1500                  # wider stills are shrunk: the page, the taps and the detector all use this size
FRAMES_FOR_REFERENCE = 5


def jpeg(img, quality=82):
    b = io.BytesIO()
    img.save(b, "JPEG", quality=quality)
    return b.getvalue()


def value(s, face):
    if s in ("X", "V"):
        return face["score"][0] if face.get("score") else 10
    try:
        return int(s)
    except ValueError:
        return 0


class Spotter:
    def __init__(self, data_dir, interval=0.5, confirm=2):
        self.data_dir, self.interval, self.confirm = data_dir, interval, confirm
        self.lock = threading.Lock()
        self.phase = "setup"            # setup -> starting (taking the reference) -> live
        self.face_key = self.plane = self.det = None
        self.bullet, self.distance, self.dist_unit, self.last_t = 5.69, 100.0, "y", 0.0
        self.shots, self.next_id = [], 1
        self.frame = self.frame_size = self.view = None
        self.frame_rev = self.view_rev = 0
        self.ref_frames, self.detect_state, self.last_gray = [], "ok", None
        self.camera_ok, self.error, self.looks, self.last_look = False, "", 0, 0.0
        self.source = None
        self.stepped = self.captured = 0
        self.decode_s = self.step_s = 0.0
        self.age_s = self.capture_gap = None
        self.live_camera = False        # a camera thread is feeding stills (tests step by hand instead)
        self.focus = None               # set to a function that locks the camera's focus, when the camera app can
        self.focused = 0.0
        self.turn = None                # degrees clockwise to turn each picture; None turns landscape video upright
        self.roll = 0                   # degrees the phone is turned, from its gravity sensor (0 when it can't be read)
        self.video = False              # the pictures come from the camera's video, which has no orientation tag
        self.snap = 0.0                 # how far the taps moved to sit on the printed target; 0 means they couldn't be snapped

    # ---- the camera side
    def decode(self, raw):
        im = Image.open(io.BytesIO(raw))
        im.draft("RGB", (MAX_W, MAX_W))                   # a phone's 12 MP still decodes at half or quarter size, several times faster
        im = ImageOps.exif_transpose(im).convert("RGB")
        if self.turn is None and self.video:                  # video frames carry no orientation tag: the sensor's landscape, turned upright
            ang = self.roll - (90 if im.width > im.height else 0)
            if ang % 360:
                im = im.rotate(ang, expand=True)
        elif self.turn:
            im = im.rotate(-self.turn, expand=True)
        if im.width > MAX_W:
            im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.BILINEAR)
        return im, np.asarray(im.convert("L"), np.float32)

    def step(self, raw, arrived=None):
        """One still from the camera (arrived: when it was taken, to measure how old it is when the look is done)."""
        t_in = time.time()
        im, gray = self.decode(raw)
        self.decode_s = time.time() - t_in
        self.last_gray = gray
        with self.lock:
            self.frame, self.frame_size, self.frame_rev = jpeg(im), im.size, self.frame_rev + 1
            self.camera_ok, self.error = True, ""
            phase = self.phase
        if phase == "starting":
            self.ref_frames.append(gray)
            if len(self.ref_frames) >= FRAMES_FOR_REFERENCE:
                det = Detector(self.plane, self.bullet, confirm=self.confirm, black_r=black_r(self.face()))
                det.start(self.ref_frames)
                view = self.plane.straighten(self.ref_frames[0])
                self.ref_frames = []
                with self.lock:
                    self.det, self.phase, self.detect_state = det, "live", "ok"
                    self._show(view)
        elif phase == "live":
            t = time.time()
            res = self.det.look(gray)
            with self.lock:
                self.detect_state, self.looks, self.last_look = res["state"], self.looks + 1, time.time() - t
                for x, y in res["holes"]:
                    if all(np.hypot(x - s["x"], y - s["y"]) > 0.6 * self.bullet for s in self.shots):
                        self._add(x, y, auto=True)
                self._show(res["view"])
        self._done(t_in, arrived)

    def debug(self):
        d = self.det
        r = lambda v, n=2: None if v is None else round(float(v), n)
        return {"look_s": r(self.last_look), "decode_s": r(self.decode_s), "step_s": r(self.step_s), "age_s": r(self.age_s),
                "capture_gap_s": r(self.capture_gap), "captured": self.captured, "processed": self.stepped,
                "dropped": max(0, self.captured - self.stepped), "looks": self.looks, "frame": self.frame_size,
                "fit": r(d.fit) if d else None, "change_pct": r(d.change_mean * 100, 2) if d and d.change_mean is not None else None,
                "candidates": d.candidates if d else None, "pending": len(d.pending) if d else None,
                "confirm": self.confirm, "paper_pct": r(d.inside.mean() * 100, 0) if d is not None and getattr(d, "inside", None) is not None else None,
                "snap_px": r(self.snap, 1), "roll_deg": self.roll, "focus_age_s": r(time.time() - self.focused, 0) if self.focused else None,
                "phase": self.phase, "detect": self.detect_state, "error": self.error or None}

    def _done(self, t_in, arrived):
        self.stepped += 1
        self.step_s = time.time() - t_in
        self.age_s = time.time() - arrived if arrived else None

    def _show(self, view):
        self.view = jpeg(Image.fromarray(np.clip(view, 0, 255).astype(np.uint8)), 85)
        self.view_rev += 1

    def run(self, source):
        """The loop for the real thing. One thread keeps taking stills, another works on the newest one, so the camera's
        wait doesn't add to the work, and a slow look never falls behind: stills it missed are dropped."""
        newest, wake = {"raw": None, "n": 0, "t": 0.0}, threading.Condition()

        def failed(e):
            with self.lock:
                self.camera_ok, self.error = False, str(e)[:200]

        def grab():
            while True:
                t = time.time()
                try:
                    raw = source()
                except Exception as e:                  # the camera dropped
                    failed(e)
                    time.sleep(2)
                    continue
                now = time.time()
                gap = now - newest["t"] if newest["t"] else None
                if gap is not None:
                    self.capture_gap = gap if self.capture_gap is None else 0.7 * self.capture_gap + 0.3 * gap
                with wake:
                    newest["raw"], newest["n"], newest["t"] = raw, newest["n"] + 1, now
                    self.captured = newest["n"]
                    wake.notify()
                time.sleep(max(0.0, self.interval - (time.time() - t)))

        threading.Thread(target=grab, daemon=True).start()
        done = 0
        while True:
            with wake:
                while newest["n"] == done:
                    wake.wait()
                raw, done, arrived = newest["raw"], newest["n"], newest["t"]
            try:
                self.step(raw, arrived)
            except Exception as e:                      # the camera sent something that isn't a picture
                failed(e)

    # ---- shots
    def _add(self, x, y, auto):
        self.last_t = max(time.time(), self.last_t + 0.001)                # every shot gets its own millisecond
        self.shots.append({"id": self.next_id, "x": round(float(x), 1), "y": round(float(y), 1), "sighter": False,
                           "auto": auto, "t": self.last_t})
        self.next_id += 1

    def face(self):
        return FACES.get(self.face_key)

    def state(self):
        with self.lock:
            face, shots = self.face(), []
            total = xs = counted = 0
            for i, s in enumerate(self.shots):
                sc = ring_score(s["x"], s["y"], self.bullet, face) if face else ""
                shots.append({**s, "n": i + 1, "score": sc})
                if not s["sighter"] and face:
                    total, counted, xs = total + value(sc, face), counted + 1, xs + (sc == "X")
            return {"phase": self.phase, "face": self.face_key, "face_name": face["name"] if face else "",
                    "bullet_mm": self.bullet, "distance": self.distance, "dist_unit": self.dist_unit, "frame_rev": self.frame_rev, "frame_size": self.frame_size,
                    "view_rev": self.view_rev, "view_r": self.plane.view_r if self.plane else None,
                    "rings": [{"r": r["r"], "dark": bool(r["dark"])} for r in face["rings"]] if face else [],
                    "detect": self.detect_state, "camera_ok": self.camera_ok, "error": self.error,
                    "debug": self.debug(), "snap_px": round(float(self.snap), 1), "look_seconds": round(self.last_look, 1), "shots": shots,
                    "total": total, "xs": xs, "counted": counted}

    def settle(self, release=False):
        """Locks the camera's focus on the target, if the camera app can (with release: after letting it refocus freely
        first). True, False, or None when it can't."""
        if not self.focus:
            return None
        ok = self.focus(release)
        if ok:
            self.focused = time.time()
        return ok

    def set_up(self, face_key, points, bullet_mm, distance=100.0, dist_unit="y"):
        face = FACES.get(face_key)
        if not face:
            raise ValueError("Pick a target face")
        if self.focus and time.time() - self.focused > 30:                # not locked a moment ago: do it before the reference
            self.settle()
        if len(points) != 4 or any(len(p) != 2 for p in points):
            raise ValueError("Tap the four edges of the black")
        R = black_r(face)
        view_r = max(max(r["r"] for r in face["rings"]), 1.5 * R)
        taps = [(float(x), float(y)) for x, y in points]
        Plane(taps, R, view_r)                                  # ValueError if the taps don't make a shape
        if self.last_gray is not None:
            snapped = refine_points(self.last_gray, taps, face["rings"])   # snap the taps onto the printed target
            self.snap = max(np.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(snapped, taps))
            taps = snapped
        else:
            self.snap = 0.0
        plane = Plane(taps, R, view_r)
        with self.lock:
            self.face_key, self.plane, self.bullet = face_key, plane, float(bullet_mm)
            self.distance, self.dist_unit = float(distance), "m" if dist_unit == "m" else "y"
            # The picture the taps were snapped to is the first of the reference, so shots are measured in its pose
            self.det, self.shots, self.phase = None, [], "starting"
            self.ref_frames = [self.last_gray] if self.last_gray is not None else []

    def save(self, name):
        with self.lock:
            face = self.face()
        st = self.state()
        os.makedirs(os.path.join(self.data_dir, "strings"), exist_ok=True)
        now = datetime.datetime.now()
        sid = now.strftime("%Y%m%d-%H%M%S")
        doc = {"source": "spotter", "id": sid, "name": name or "String " + sid, "saved": now.isoformat(timespec="seconds"),
               "ts_ms": int(now.timestamp() * 1000), "face_id": self.face_key, "face_name": st["face_name"],
               "bullet_mm": self.bullet, "distance": self.distance, "dist_unit": self.dist_unit,
               "total": st["total"], "xs": st["xs"], "counted": st["counted"],
               "shots": [{"n": s["n"], "x_mm": s["x"], "y_mm": s["y"], "score": s["score"], "sighter": s["sighter"],
                          "auto": s["auto"], "ts": int(round(s["t"] * 1000))} for s in st["shots"]]}
        with open(os.path.join(self.data_dir, "strings", sid + ".json"), "w") as f:
            json.dump(doc, f, indent=1)
        if self.view:
            with open(os.path.join(self.data_dir, "strings", sid + ".jpg"), "wb") as f:
                f.write(self.view)
        return doc


def make_app(sp):
    app = Flask(__name__, static_folder=None)
    here = os.path.dirname(os.path.abspath(__file__))

    def ok(**kw):
        return jsonify(ok=True, **kw)

    def bad(msg, code=400):
        return jsonify(error=msg), code

    @app.route("/")
    def index():
        return send_from_directory(os.path.join(here, "static"), "index.html")

    @app.route("/api/faces")
    def faces():
        return jsonify([{"key": k, "name": f["name"]} for k, f in FACES.items()])

    @app.route("/api/state")
    def state():
        return jsonify(sp.state())

    @app.route("/api/frame.jpg")
    def frame():
        if not sp.frame:
            abort(404)
        return Response(sp.frame, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.route("/api/view.jpg")
    def view():
        if not sp.view:
            abort(404)
        return Response(sp.view, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.route("/api/debug.jpg")
    def debug_view():
        """The straightened reference with the area being searched in green, what's left out dimmed red, and what changed
        in the latest look in yellow."""
        d = sp.det
        if d is None or getattr(d, "ref", None) is None:
            abort(404)
        g = np.clip(d.ref, 0, 255)
        rgb = np.stack([g, g, g], axis=-1)
        used = d.inside
        rgb[~used] = rgb[~used] * 0.35 + np.array([150, 0, 0]) * 0.65
        rgb[used] = rgb[used] * 0.8 + np.array([0, 50, 0])
        if d.change_map is not None:
            rgb[d.change_map] = (255, 220, 0)
        im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
        if im.width > 700:
            im = im.resize((700, round(im.height * 700 / im.width)), Image.BILINEAR)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return Response(buf.getvalue(), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.route("/api/setup", methods=["POST"])
    def setup():
        d = request.get_json(silent=True) or {}
        try:
            sp.set_up(d.get("face"), d.get("points") or [], d.get("bullet_mm") or 5.69, d.get("distance") or 100.0,
                      d.get("dist_unit") or "y")
        except (ValueError, TypeError) as e:
            return bad(str(e))
        return ok()

    @app.route("/api/find", methods=["POST"])
    def find():
        """Frees the focus and locks it again on the target, takes fresh stills, then finds the black."""
        rev = sp.frame_rev
        if sp.video and sp.turn is None:
            r = gravity_roll()
            if r is not None:
                sp.roll = r
        focus = sp.settle(release=True)
        if sp.live_camera:                               # wait for two stills taken after the focus settled
            end = time.time() + 10
            while sp.frame_rev < rev + 2 and time.time() < end:
                time.sleep(0.2)
        g = sp.last_gray
        pts = find_black(g) if g is not None else None
        if not pts:
            return bad("Couldn't find the target's black. Tap its edge instead.")
        return jsonify({"points": [[round(x, 1), round(y, 1)] for x, y in pts], "focus": focus})

    @app.route("/api/back", methods=["POST"])
    def back():
        with sp.lock:
            sp.phase = "setup"
        return ok()

    @app.route("/api/retake", methods=["POST"])
    def retake():
        with sp.lock:
            if sp.plane:
                sp.ref_frames, sp.det, sp.phase = [], None, "starting"
        return ok()

    @app.route("/api/new", methods=["POST"])
    def new():
        with sp.lock:
            sp.shots = []
        return ok()

    @app.route("/api/shots", methods=["POST"])
    def add_shot():
        d = request.get_json(silent=True) or {}
        try:
            x, y = float(d["x"]), float(d["y"])
        except (KeyError, TypeError, ValueError):
            return bad("Need x and y in mm")
        with sp.lock:
            sp._add(x, y, auto=False)
        return ok()

    @app.route("/api/shots/<int:sid>", methods=["PATCH", "DELETE"])
    def one_shot(sid):
        with sp.lock:
            s = next((s for s in sp.shots if s["id"] == sid), None)
            if not s:
                return bad("No such shot", 404)
            if request.method == "DELETE":
                sp.shots.remove(s)
            else:
                d = request.get_json(silent=True) or {}
                for k in ("x", "y"):
                    if k in d:
                        s[k] = round(float(d[k]), 1)
                if "sighter" in d:
                    s["sighter"] = bool(d["sighter"])
        return ok()

    @app.route("/api/save", methods=["POST"])
    def save():
        if not sp.face_key:
            return bad("Nothing to save yet")
        return jsonify(sp.save((request.get_json(silent=True) or {}).get("name", "")))

    @app.route("/api/strings")
    def strings():
        d, out = os.path.join(sp.data_dir, "strings"), []
        for f in sorted(os.listdir(d), reverse=True) if os.path.isdir(d) else []:
            if f.endswith(".json"):
                j = json.load(open(os.path.join(d, f)))
                out.append({k: j[k] for k in ("id", "name", "saved", "face_name", "total", "xs", "counted")})
        return jsonify(out)

    def saved_docs(ids=None):
        d = os.path.join(sp.data_dir, "strings")
        names = sorted(f for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []
        docs = [json.load(open(os.path.join(d, f))) for f in names]
        return [x for x in docs if ids is None or x["id"] in ids]

    @app.route("/api/export.tar")
    def export_all():
        """Every saved string, as one ShotMarker-style export for the reloading app's Upload Sessions."""
        docs = saved_docs()
        if not docs:
            abort(404)
        return Response(build_tar(docs), mimetype="application/x-tar",
                        headers={"Content-Disposition": "attachment; filename=spotter-export.tar"})

    @app.route("/api/strings/<sid>.tar")
    def string_tar(sid):
        if not sid.replace("-", "").isdigit():
            abort(404)
        docs = saved_docs({sid})
        if not docs:
            abort(404)
        return Response(build_tar(docs), mimetype="application/x-tar",
                        headers={"Content-Disposition": f"attachment; filename=spotter-{sid}.tar"})

    @app.route("/api/strings/<sid>.json")
    def string(sid):
        if not sid.replace("-", "").isdigit():
            abort(404)
        p = os.path.join(sp.data_dir, "strings", sid + ".json")
        if not os.path.exists(p):
            abort(404)
        return Response(open(p).read(), mimetype="application/json",
                        headers={"Content-Disposition": f"attachment; filename=spotter-{sid}.json"})
    return app


def my_address():
    """This machine's address on the Wi-Fi, for telling the person where to point the iPad."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.connect(("192.0.2.1", 9))                 # nothing is sent; it only picks the way out
            return so.getsockname()[0]
    except OSError:
        return socket.gethostname()


def camera_parts(url):
    """(the address without a login, the headers to send with it, a TLS setting that accepts the phone's own certificate)"""
    import base64, ssl, urllib.parse
    u = urllib.parse.urlsplit(url)
    headers = {}
    if u.username:                                   # http://user:password@host:4444/video/snapshot
        token = base64.b64encode(f"{urllib.parse.unquote(u.username)}:{urllib.parse.unquote(u.password or '')}".encode()).decode()
        headers["Authorization"] = "Basic " + token
        u = u._replace(netloc=u.netloc.rsplit("@", 1)[1])
    return u.geturl(), headers, ssl._create_unverified_context()


def focus_lock_for(url):
    """A function that makes the Android IP Camera app scan for focus once on what it's pointed at and hold it, or None.
    Its settings are query parameters on a plain GET to its root address."""
    import urllib.parse
    full, headers, tls = camera_parts(url)
    u = urllib.parse.urlsplit(full)
    base = f"{u.scheme}://{u.netloc}/"
    def lock(release=False):
        try:
            if release:                                  # let continuous autofocus find the target afresh, then hold it
                urllib.request.urlopen(urllib.request.Request(base + "?focus_lock=off", headers=headers), timeout=8, context=tls).read()
                time.sleep(2.0)
            for q in ("focus_lock=on", "focus_refocus=1"):
                urllib.request.urlopen(urllib.request.Request(base + "?" + q, headers=headers), timeout=8, context=tls).read()
            time.sleep(2.5)                              # the scan takes a moment, and stills wait for it anyway
            return True
        except Exception:
            return False
    return lock


def set_video_size(url, res):
    """Asks the Android IP Camera app for a video size (max, high, or WxH such as 1920x1080) at full scale, then reads back
    what it settled on. Returns a line to print."""
    import urllib.parse
    full, headers, tls = camera_parts(url)
    u = urllib.parse.urlsplit(full)
    base = f"{u.scheme}://{u.netloc}/"
    def get(path):
        return urllib.request.urlopen(urllib.request.Request(base + path, headers=headers), timeout=8, context=tls).read()
    try:
        get(f"?resolution={res}")
        get("?scale=1.0")
        time.sleep(2.5)                                  # the camera restarts at the new size
    except Exception:
        return "the camera app didn't answer; using its own setting"
    try:
        found = {}
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in ("effectiveResolution", "scale") and not isinstance(v, (dict, list)):
                        found.setdefault(k, v)
                    elif k == "sizes" and isinstance(v, list) and v and isinstance(v[0], dict):
                        found.setdefault("sizes available", ", ".join("%sx%s" % (x.get("w"), x.get("h")) for x in v[:12]))
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(json.loads(get("info.json")))
        return "asked for %s at scale 1.0; the app reports %s" % (res, ", ".join("%s %s" % kv for kv in found.items()) or "nothing useful")
    except Exception:
        return "asked for %s at scale 1.0 (couldn't read back what it settled on)" % res


def gravity_roll():
    """How far the phone is turned in its own plane, to the nearest 90 degrees, from Termux:API's gravity sensor; None if it
    can't be read. 0 is upright. Positive is the phone's right edge tipped up (its picture needs turning that far counterclockwise)."""
    try:
        out = subprocess.run(["termux-sensor", "-s", "gravity", "-n", "1"], capture_output=True, text=True, timeout=8).stdout
        v = next(iter(json.loads(out).values()))["values"]
        return int(round(math.degrees(math.atan2(v[0], v[1])) / 90)) * 90 % 360
    except Exception:
        return None


def mjpeg_source(url):
    """A function returning the newest picture of a camera's MJPEG stream, waiting for one that's new. The stream is read by
    its own thread, so the picture is never older than a frame or two, and nothing waits for a still to be taken."""
    full, headers, tls = camera_parts(url)
    got, wake = {"raw": None, "n": 0, "err": None}, threading.Condition()

    def reader():
        while True:
            try:
                resp = urllib.request.urlopen(urllib.request.Request(full, headers=headers), timeout=10, context=tls)
                buf = b""
                while True:
                    chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                    if not chunk:
                        raise ConnectionError("the stream ended")
                    buf += chunk
                    while True:
                        a = buf.find(b"\xff\xd8")
                        if a < 0:
                            buf = buf[-1:]
                            break
                        size = None
                        h = buf.rfind(b"Content-Length:", max(0, a - 300), a)
                        if h >= 0:
                            try:
                                size = int(buf[h + 15:buf.index(b"\r", h)])
                            except ValueError:
                                size = None
                        if size:
                            if len(buf) < a + size:
                                break
                            frame, buf = buf[a:a + size], buf[a + size:]
                        else:
                            b = buf.find(b"\xff\xd9", a + 2)
                            if b < 0:
                                break
                            frame, buf = buf[a:b + 2], buf[b + 2:]
                        with wake:
                            got["raw"], got["n"], got["err"] = frame, got["n"] + 1, None
                            wake.notify_all()
            except Exception as e:
                with wake:
                    got["err"] = str(e) or type(e).__name__
                    wake.notify_all()
                time.sleep(2)

    threading.Thread(target=reader, daemon=True).start()
    seen = [0]

    def newest():
        with wake:
            end = time.time() + 15
            while got["n"] == seen[0] and not got["err"] and time.time() < end:
                wake.wait(1.0)
            if got["n"] == seen[0]:
                raise RuntimeError(got["err"] or "no pictures from the stream in 15 s")
            seen[0] = got["n"]
            return got["raw"]
    return newest


def sources(args):
    """(a function returning the next still's bytes, extra routes for the sim)"""
    if args.camera:
        base, headers, tls = camera_parts(args.camera)
        req = urllib.request.Request(base, headers=headers)
        return lambda: urllib.request.urlopen(req, timeout=8, context=tls).read(), None
    if args.stream:
        return mjpeg_source(args.stream), None
    if args.folder:
        files = sorted(os.path.join(args.folder, f) for f in os.listdir(args.folder) if f.lower().endswith((".jpg", ".jpeg", ".png")))
        pos = [0]
        def replay():
            f = files[min(pos[0], len(files) - 1)]
            pos[0] += 1
            return open(f, "rb").read()
        return replay, None
    from simulate import Scene
    sc, lk = Scene(FACES[args.sim], seed=1, wind=1.0, light=0.1), threading.Lock()
    for x, y in ((12, 20), (-30, 8)):
        sc.shoot(x, y)                                               # holes from an earlier string
    def grab():
        with lk:
            return sc.jpeg()
    def routes(app):
        @app.route("/sim/shoot")
        def shoot():
            with lk:
                sc.shoot(float(request.args["x"]), float(request.args["y"]))
            return jsonify(ok=True)
        @app.route("/sim/points")
        def points():
            k = min(1.0, MAX_W / sc.w)
            return jsonify([[x * k, y * k] for x, y in sc.points])
    return grab, routes


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--camera", help="URL that returns the current picture, e.g. http://127.0.0.1:8080/shot.jpg")
    ap.add_argument("--keep", metavar="DIR", help="also save every still in this folder, so a run can be replayed with --folder")
    g.add_argument("--stream", help="URL of the camera's MJPEG video, e.g. http://127.0.0.1:4444/video/mjpeg: the newest frame, with no wait for a still")
    g.add_argument("--folder", help="a folder of stills, replayed in name order")
    g.add_argument("--sim", metavar="FACE", help="made-up stills of a target face such as NRA_MR31")
    ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    ap.add_argument("--turn", type=int, choices=(0, 90, 180, 270), help="turn each picture this many degrees clockwise (video is turned upright by itself; use 270 if it comes out upside down)")
    ap.add_argument("--res", default="2048x1536", help="video size to ask the camera app for with --stream: WxH, or max, high, medium, low (default 2048x1536, the phone's 4:3 size that is still quick to read)")
    ap.add_argument("--port", type=int, default=5070)
    ap.add_argument("--interval", type=float, default=0.5, help="least seconds between stills")
    ap.add_argument("--confirm", type=int, default=2, help="looks a change must last before it counts as a hole (1 is quicker, 2 is steadier)")
    a = ap.parse_args()
    sp = Spotter(a.data, a.interval, a.confirm)
    if a.stream and a.res != "none":
        print("Video size:", set_video_size(a.stream, a.res))
    source, routes = sources(a)
    sp.video, sp.turn = bool(a.stream), a.turn
    if sp.video and sp.turn is None:
        r = gravity_roll()
        sp.roll = r or 0
        print("Phone turned %s degrees (gravity sensor)." % sp.roll if r is not None else "No gravity sensor: assuming the phone is upright.")
    if a.camera or a.stream:
        sp.focus = focus_lock_for(a.camera or a.stream)
    if a.keep:
        os.makedirs(a.keep, exist_ok=True)
        grab, count = source, [0]
        def source():
            raw = grab()
            count[0] += 1
            with open(os.path.join(a.keep, "%05d.jpg" % count[0]), "wb") as f:
                f.write(raw)
            return raw
    app = make_app(sp)
    if routes:
        routes(app)
    sp.live_camera = True
    threading.Thread(target=sp.run, args=(source,), daemon=True).start()
    print("\nOpen this on the iPad or iPhone (same Wi-Fi):  http://%s:%d\n" % (my_address(), a.port), flush=True)
    app.run(host="0.0.0.0", port=a.port, threaded=True)
