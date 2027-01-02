"""Paper target photos (paper_scan.py). Needs OpenCV and NumPy: pip install opencv-python-headless numpy

Photos are made here rather than stored: a page drawn the way Print a target draws it (or an official face), with
holes at known places, then tilted, turned, blurred, unevenly lit and saved as a JPEG like a phone would.
"""
import os, sys, json
import numpy as np
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import paper_scan as ps

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)) if (extra and not cond) else ""))

_t = open(os.path.join(ROOT, "static", "faces.js"), encoding="utf-8").read()
FACES = json.loads(_t[_t.index("{", _t.index("SM_FACES")):_t.rindex("}") + 1])

# The printed page, as app.py lays it out (TGT_MARGIN 0.4, TGT_MARK 0.5, TGT_TOP 1.45, TGT_BOTTOM 1.0)
W, H = 8.5, 11.0
PAGE = {"W": W, "H": H, "mark_center": 0.65, "cx": W / 2, "cy_top": H - (1.0 + (H - 1.45 - 1.0) / 2),
        "top": 1.45, "bottom": 1.0, "margin": 0.4}

def sr1_rings():
    s, sh = 0.5, 0.5 * 0.308 * 25.4 / 2
    return sorted(({"r": r["r"] * s - sh, "score": r["score"], "dark": r["dark"]} for r in FACES["NRA_SR"]["rings"]),
                  key=lambda r: r["r"])

DPI = 150                       # the drawn page, before the "camera"
def draw_page(rings, holes, bullet_mm, marks=True, code="RLT1|NRA_SR|0.50000|1|0.308|letter", line=2):
    k = DPI / 25.4
    img = np.full((int(H * DPI), int(W * DPI), 3), 250, np.uint8)
    cx, cy = PAGE["cx"] * DPI, PAGE["cy_top"] * DPI
    for r in reversed(rings):
        cv2.circle(img, (int(cx), int(cy)), int(r["r"] * k), (20, 20, 20) if r["dark"] else (250, 250, 250), -1, cv2.LINE_AA)
        cv2.circle(img, (int(cx), int(cy)), int(r["r"] * k), (250, 250, 250) if r["dark"] else (20, 20, 20), line, cv2.LINE_AA)
    if marks:
        img[:int(1.45 * DPI)] = 250; img[int((H - 1.0) * DPI):] = 250
        for x, y in ((0.4, 0.4), (W - 0.9, 0.4), (0.4, H - 0.9), (W - 0.9, H - 0.9)):
            x0, y0 = int(x * DPI), int(y * DPI)
            img[y0:y0 + int(0.5 * DPI), x0:x0 + int(0.5 * DPI)] = 15
            img[y0 + int(0.15 * DPI):y0 + int(0.35 * DPI), x0 + int(0.15 * DPI):x0 + int(0.35 * DPI)] = 250
        q = cv2.QRCodeEncoder.create().encode(code)
        q = cv2.resize(q, (int(0.8 * DPI),) * 2, interpolation=cv2.INTER_NEAREST)
        x0, y0 = int((W - 0.4 - 0.5 - 0.15 - 0.8) * DPI), int(0.4 * DPI)
        img[y0:y0 + q.shape[0], x0:x0 + q.shape[1]] = cv2.cvtColor(q, cv2.COLOR_GRAY2BGR)
        cv2.putText(img, "SR (200) at 100 yd", (int(1.1 * DPI), int(0.6 * DPI)), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    for x, y in holes:                       # mm from the aim point, y up
        p = (int(cx + x * k), int(cy - y * k))
        inside = (x * x + y * y) ** 0.5 < max(r["r"] for r in rings if r["dark"])
        rr = int(bullet_mm / 2 * k)
        if inside:                           # torn, lighter edge in the black with the dark backer in the middle
            cv2.circle(img, p, rr + 2, (95, 95, 95), -1, cv2.LINE_AA); cv2.circle(img, p, max(1, rr - 2), (55, 50, 45), -1, cv2.LINE_AA)
        else:
            cv2.circle(img, p, rr + 2, (150, 150, 150), -1, cv2.LINE_AA); cv2.circle(img, p, rr, (40, 35, 30), -1, cv2.LINE_AA)
    return img

def camera(page, tilt=0.06, turn=0.0, seed=1, size=(3000, 2400)):
    """The page photographed: on a backer, at an angle, turned, a little soft, lit from one side, saved as a JPEG."""
    rng = np.random.default_rng(seed)
    h, w = page.shape[:2]
    Hs, Ws = size
    sc = 0.8 * min(Ws / w, Hs / h)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    cx, cy = Ws / 2, Hs / 2
    dst = []
    for (x, y) in src:
        X, Y = (x - w / 2) * sc, (y - h / 2) * sc
        X, Y = X * np.cos(turn) - Y * np.sin(turn), X * np.sin(turn) + Y * np.cos(turn)
        X *= 1 + tilt * (Y / (h * sc))       # the top farther away than the bottom
        dst.append([cx + X + rng.normal(0, 6), cy + Y + rng.normal(0, 6)])
    M = cv2.getPerspectiveTransform(src, np.float32(dst))
    out = cv2.warpPerspective(page, M, (Ws, Hs), borderValue=(150, 175, 190))
    out = cv2.GaussianBlur(out, (5, 5), 1.2).astype(np.float32)
    out *= np.linspace(0.8, 1.05, Ws)[None, :, None]
    out += rng.normal(0, 4, out.shape)
    ok, buf = cv2.imencode(".jpg", np.clip(out, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes()

def match(found, truth, tol=1.5):
    """How many true holes have a found hole within tol mm, and how many found holes are extra."""
    used, hits = set(), 0
    for tx, ty in truth:
        best = min(((i, (f["x_mm"] - tx) ** 2 + (f["y_mm"] - ty) ** 2) for i, f in enumerate(found) if i not in used),
                   key=lambda t: t[1], default=None)
        if best and best[1] <= tol * tol:
            used.add(best[0]); hits += 1
    return hits, len(found) - len(used)

rings = sr1_rings()
printed = lambda code: (PAGE, rings) if code["face"] == "NRA_SR" else None
HOLES = [(3, 4), (-12, 8), (20, -15), (-30, -25), (45, 10), (0, 60), (-70, 30), (95, -40), (-15, -95), (60, 70)]
BUL = 7.82

page = draw_page(rings, HOLES, BUL)
for name, kw in [("square on", {"tilt": 0.0}), ("tilted", {"tilt": 0.08}), ("turned 10 degrees", {"turn": 0.17}),
                 ("upside down", {"turn": np.pi})]:
    res = ps.scan(camera(page, **kw), FACES, printed, bullet_mm=BUL)
    hits, extra = match(res["holes"], HOLES)
    check(f"printed target {name}: the code is read", res["kind"] == "printed" and res["face"] == "NRA_SR", res["kind"])
    check(f"printed target {name}: holes found within 1.5 mm ({hits}/{len(HOLES)}, {extra} extra)", hits >= 9 and extra <= 1)

# The corner marks put the aim point where it belongs: a hole drawn at the center is found there
res = ps.scan(camera(draw_page(rings, [(0, 0)], BUL), tilt=0.08), FACES, printed, bullet_mm=BUL)
c = [h for h in res["holes"] if abs(h["x_mm"]) < 3 and abs(h["y_mm"]) < 3]
check("printed target: a hole at the aim point is found there (within 1 mm)", c and abs(c[0]["x_mm"]) <= 1 and abs(c[0]["y_mm"]) <= 1, res["holes"])

# Holes on ring lines (the X, the 10, the edge of the black, the 8): found, and not pulled off center by the line
ON = [(17.1, 0), (0, -42.5), (-57.0, 57.0), (-83.9, -83.9)]
res = ps.scan(camera(draw_page(rings, ON, BUL), tilt=0.05), FACES, printed, bullet_mm=BUL)
hits, extra = match(res["holes"], ON, tol=1.0)
check(f"printed target: holes on ring lines found within 1 mm ({hits}/4, {extra} extra)", hits == 4 and extra == 0, res["holes"])

# Overlapping holes: every bullet is counted, as separate holes when they can be told apart, or as one hole of 2
for gap in (4, 2):
    res = ps.scan(camera(draw_page(rings, [(10, 10), (10 + gap, 11), (-40, 0)], BUL)), FACES, printed, bullet_mm=BUL)
    check(f"printed target: two holes {gap} mm apart both count", sum(h["n"] for h in res["holes"]) == 3, res["holes"])

# An official face: no marks or code, so the face is picked; the black gives the scale
face_rings = sorted(({"r": r["r"], "score": r["score"], "dark": r["dark"]} for r in FACES["NRA_SR1"]["rings"]), key=lambda r: r["r"])
page = draw_page(face_rings, HOLES, BUL, marks=False)
# Taken upright: a circle can't tell how far the photo is turned, so a turned photo turns the group with it
# (scores and group size are the same either way)
res = ps.scan(camera(page, tilt=0.0), FACES, printed, face_key="NRA_SR1", bullet_mm=BUL)
hits, extra = match(res["holes"], HOLES, tol=2.0)
check(f"official face: straightened from the black, holes within 2 mm ({hits}/{len(HOLES)}, {extra} extra)", res["kind"] == "face" and hits >= 9 and extra <= 1)
# A full-size phone photo: the printed ring lines outside the black make closed circles too, which mustn't be
# taken for the black (that shrank the whole target to half size)
big = draw_page(face_rings, HOLES, BUL, marks=False, line=5)
cv2.circle(big, (int(PAGE["cx"] * DPI), int(PAGE["cy_top"] * DPI)), int(112 * DPI / 25.4), (20, 20, 20), 6, cv2.LINE_AA)   # a closed ring line outside the black
res = ps.scan(camera(big, tilt=0.0, size=(5600, 4200)), FACES, printed, face_key="NRA_SR1", bullet_mm=BUL)
hits, extra = match(res["holes"], HOLES, tol=2.0)
check(f"official face, full-size photo: the black is the black, holes within 2 mm ({hits}/{len(HOLES)}, {extra} extra)", hits >= 9 and extra <= 1)
try:
    ps.scan(camera(page), FACES, printed)
    check("official face without a face picked asks for one", False)
except ValueError as e:
    check("official face without a face picked asks for one", "Pick the target face" in str(e), e)
try:
    ps.scan(b"not a photo", FACES, printed)
    check("a file that isn't a photo gets a clear message", False)
except ValueError as e:
    check("a file that isn't a photo gets a clear message", "JPEG" in str(e))

# Phone photo sizes where the heading's letters and the code's squares were once taken for the corner marks
one = draw_page(rings, [(3, 4)], BUL)
bad = [f"{w}x{h}" for (h, w) in ((4032, 3024), (3200, 2400), (2000, 1500)) for seed in (1, 2)
       if len(ps.scan(camera(one, seed=seed, size=(h, w)), FACES, printed, bullet_mm=BUL)["holes"]) != 1]
check("printed page found at 3024x4032, 2400x3200 and 1500x2000", not bad, bad)

# A store-bought center, the black filling most of the sheet, photographed at a steep angle (a camera below the
# target or off to the side): the sheet's corners square it up first. The black alone can't undo that.
b19 = [r for r in FACES["CMP_RFS"]["rings"] if r["r"] <= 100.0]
k = DPI / 25.4; side = int(9 * DPI)
sheet = np.full((side, side, 3), 250, np.uint8); c0 = (side // 2, side // 2)
for r in reversed(b19):
    cv2.circle(sheet, c0, int(r["r"] * k), (20, 20, 20) if r["dark"] else (250, 250, 250), -1, cv2.LINE_AA)
    cv2.circle(sheet, c0, int(r["r"] * k), (250, 250, 250) if r["dark"] else (20, 20, 20), 2, cv2.LINE_AA)
B19_HOLES = [(5, 8), (-18, 4), (30, -20), (-45, -35), (60, 15), (0, 70), (-75, 30), (20, -85)]
for x, y in B19_HOLES:
    p = (int(c0[0] + x * k), int(c0[1] - y * k)); rr = int(5.7 / 2 * k)
    if x * x + y * y < 25 ** 2:              # the white 10 and X: a dark hole
        cv2.circle(sheet, p, rr + 2, (150, 150, 150), -1, cv2.LINE_AA); cv2.circle(sheet, p, rr, (40, 35, 30), -1, cv2.LINE_AA)
    else:
        cv2.circle(sheet, p, rr + 2, (95, 95, 95), -1, cv2.LINE_AA); cv2.circle(sheet, p, max(1, rr - 2), (55, 50, 45), -1, cv2.LINE_AA)
res = ps.scan(camera(sheet, tilt=0.15, seed=2, size=(4032, 3024)), FACES, printed, face_key="CMP_RFS", bullet_mm=5.7)
hits, extra = match(res["holes"], B19_HOLES, tol=2.0)
check(f"B-19 center at a steep angle: squared up by the sheet, holes within 2 mm ({hits}/8, {extra} extra)", hits == 8 and extra == 0)
side_on = np.ascontiguousarray(np.rot90(draw_page(FACES_SR1 := sorted(FACES["NRA_SR1"]["rings"], key=lambda r: r["r"]), HOLES, BUL, marks=False)))
photo = cv2.imdecode(np.frombuffer(camera(side_on, tilt=0.15, seed=4, size=(3024, 4032)), np.uint8), 1)
photo = cv2.imencode(".jpg", np.ascontiguousarray(np.rot90(photo, -1)))[1].tobytes()
res = ps.scan(photo, FACES, printed, face_key="NRA_SR1", bullet_mm=BUL)
hits, extra = match(res["holes"], HOLES, tol=2.0)
check(f"SR-1 from off to the side: holes within 2 mm ({hits}/{len(HOLES)}, {extra} extra)", hits >= 9 and extra <= 1)

# Staples are thin bars, at any angle: not holes
pg = draw_page(rings, HOLES, BUL)
k = DPI / 25.4
for (x, y, ang) in ((-90, -60, 0.8), (85, 55, 2.3), (-60, 85, 0.0)):        # mm from the aim point, y up
    c = (PAGE["cx"] * DPI + x * k, PAGE["cy_top"] * DPI - y * k)
    box = cv2.boxPoints((c, (13 * k, 1.4 * k), np.degrees(ang)))
    cv2.fillPoly(pg, [np.int32(box)], (120, 125, 130), cv2.LINE_AA)
res = ps.scan(camera(pg), FACES, printed, bullet_mm=BUL)
hits, extra = match(res["holes"], HOLES)
check(f"staples at any angle aren't taken for holes ({extra} extra)", extra == 0 and hits >= 9, res["holes"])

# The date the photo was taken, from its EXIF data (big- and little-endian files both occur)
import struct
def with_exif(jpg, when, end=">"):
    dt = when.encode() + b"\0"                                   # "2026:12:30 09:41:07", 20 bytes
    p16, p32 = (lambda v: struct.pack(end + "H", v)), (lambda v: struct.pack(end + "I", v))
    head = (b"MM" if end == ">" else b"II") + p16(42) + p32(8)
    ifd0 = p16(1) + p16(0x8769) + p16(4) + p32(1) + p32(26) + p32(0)        # one entry: where the Exif block is
    exif = p16(1) + p16(0x9003) + p16(2) + p32(len(dt)) + p32(44) + p32(0)   # DateTimeOriginal, text at 44
    tiff = head + ifd0 + exif + dt
    app1 = b"Exif\0\0" + tiff
    return jpg[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + jpg[2:]
plain = camera(draw_page(rings, HOLES, BUL))
check("photo date: read from EXIF (big-endian)", ps.photo_date(with_exif(plain, "2026:12:30 09:41:07")) == "2026-12-30")
check("photo date: read from EXIF (little-endian)", ps.photo_date(with_exif(plain, "2025:07:04 18:00:00", "<")) == "2025-07-04")
check("photo date: none without EXIF, and the scan says so", ps.photo_date(plain) is None and ps.photo_date(b"junk") is None)
res = ps.scan(with_exif(plain, "2026:12:30 09:41:07"), FACES, printed, bullet_mm=BUL)
check("photo date: the scan returns it", res["taken"] == "2026-12-30", res.get("taken"))

print("\n%d/%d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
