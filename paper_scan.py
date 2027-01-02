"""Reads a photo of a paper target: straightens it, finds the aim point and the scale, and suggests where the holes are.

Two kinds of target:
  - one printed by the app (Print a target): its QR code gives the face and scale, and its four corner marks
    straighten the photo exactly, tilt included;
  - an official face (SR-1, MR-31, ...): the photo is straightened and scaled from the black, whose size the face gives.
    This corrects a photo taken at an angle only roughly, so the photo should be taken square on.

Holes are suggestions. The person checks them, adds the ones missed (holes in the black are the hard ones) and marks
a ragged hole as two. Everything here works in the straightened image, PX pixels to the millimeter, and returns
positions in mm from the aim point, x to the right and y up, the same as ShotMarker shots.
"""
import cv2
import numpy as np

PX = 6.0                    # pixels per mm in the straightened image: a .224 hole is about 34 px across
MAX_SIDE = 4000             # photos larger than this are shrunk first; it's plenty, and keeps memory in check


def decode_image(data):
    """The photo as a BGR array, turned upright from its EXIF orientation (OpenCV does that when reading a JPEG)."""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("That file isn't a photo the app can read. Use a JPEG or PNG.")
    s = MAX_SIDE / max(img.shape[:2])
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


def photo_date(data):
    """When a JPEG was taken, from its EXIF data, as "YYYY-MM-DD"; None if it doesn't say.
    DateTimeOriginal (when the shutter fired) is preferred to DateTime (when the file was last changed)."""
    import struct
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker, size = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\0\0":
            t = data[i + 10:i + 2 + size]                     # the TIFF block: offsets count from its start
            end = "<" if t[:2] == b"II" else ">"
            u16 = lambda o: struct.unpack(end + "H", t[o:o + 2])[0]
            u32 = lambda o: struct.unpack(end + "I", t[o:o + 4])[0]
            def tags(off):
                out = {}
                if off + 2 > len(t):
                    return out
                for k in range(u16(off)):
                    e = off + 2 + 12 * k
                    if e + 12 > len(t):
                        break
                    out[u16(e)] = (u16(e + 2), u32(e + 4), u32(e + 8))
                return out
            def text(entry):
                typ, n, val = entry
                if typ != 2 or n < 10 or val + n > len(t):
                    return None
                return t[val:val + n].split(b"\0")[0].decode("ascii", "replace")
            try:
                ifd0 = tags(u32(4))
                when = None
                if 0x8769 in ifd0:                            # the Exif block, where DateTimeOriginal lives
                    ex = tags(ifd0[0x8769][2])
                    when = text(ex[0x9003]) if 0x9003 in ex else None
                if not when and 0x0132 in ifd0:
                    when = text(ifd0[0x0132])
            except struct.error:
                return None
            if when and len(when) >= 10 and when[4] == ":" and when[7] == ":" and when[:4] != "0000":
                return f"{when[:4]}-{when[5:7]}-{when[8:10]}"
            return None
        if marker in (0xD9, 0xDA):                            # end of image, or the picture data itself
            return None
        i += 2 + size
    return None


def _parse_code(text):
    parts = (text or "").split("|")
    if len(parts) != 6 or parts[0] != "RLT1":
        return None
    try:
        return {"face": parts[1], "scale": float(parts[2]), "nra": parts[3] == "1", "cal": float(parts[4]), "paper": parts[5]}
    except ValueError:
        return None


def read_code(img, marks, mark_center=0.65):
    """The app's code on a printed target, read from the straightened top right corner: (fields, the marks in page
    order), or (None, None). The marks come in photo order, so each of the four ways round is tried; the one where
    the code reads is the right one. A code read straight from a tilted photo is much less reliable than this."""
    dets = (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco())
    W, H = 8.5, 11.0                            # any page will do: the code sits by the top right mark on all of them
    # px per inch: the code's squares need to be big for a soft photo; a small photo needs them bigger still
    for k, rot in [(k, r) for k in (400.0, 600.0) for r in range(4)]:
        dst = np.float32([[mark_center, mark_center], [W - mark_center, mark_center],
                          [W - mark_center, H - mark_center], [mark_center, H - mark_center]]) * k
        order = np.roll(np.float32(marks), -rot, axis=0)
        M = cv2.getPerspectiveTransform(order, dst)
        x0, x1, y0, y1 = int((W - 2.4) * k), int((W - 0.6) * k), int(0.15 * k), int(1.5 * k)
        T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64) @ M
        crop = cv2.warpPerspective(img, T, (x1 - x0, y1 - y0), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
        for det in dets:
            code = _parse_code(det.detectAndDecode(crop)[0])
            if code:
                return code, order
    return None, None


def _square(c):
    """True when a contour is a convex four-sided shape about as wide as it is tall."""
    peri = cv2.arcLength(c, True)
    ap = cv2.approxPolyDP(c, 0.06 * peri, True)
    if len(ap) != 4 or not cv2.isContourConvex(ap):
        return False
    (_, _), (w, h), _ = cv2.minAreaRect(c)
    return min(w, h) > 0 and max(w, h) / min(w, h) < 2.2     # a tilted photo squashes the squares a little


def find_marks(img):
    """The four corner marks (solid squares with a small white square inside), as their centers going clockwise
    from the top left of the photo. None if four aren't found. Which one is the page's top left comes from the code."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    found = []
    minA = (min(gray.shape) / 120.0) ** 2
    big = int(min(gray.shape) / 12) | 1                 # about twice a mark's size in a photo filled by the page
    # Every pass is used: one alone can pass over the real marks (noise in their centers) yet find look-alikes
    for block in sorted({51, 101, max(101, big)}):
        bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 15)
        cs, hier = cv2.findContours(bw, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:
            continue
        hier = hier[0]
        for i, c in enumerate(cs):
            a = cv2.contourArea(c)
            if a < minA or not _square(c):
                continue
            ch = hier[i][2]
            kids = []
            while ch != -1:
                if cv2.contourArea(cs[ch]) > 0.01 * a:      # specks of noise don't count
                    kids.append(ch)
                ch = hier[ch][0]
            # The mark has one hole about 0.16 of its area (0.2 in inside 0.5 in), with nothing inside the hole.
            # A QR code's finder squares have a hole half their area with a square inside it, so they're left out.
            if len(kids) != 1 or hier[kids[0]][2] != -1 and cv2.contourArea(cs[hier[kids[0]][2]]) > 0.01 * a:
                continue
            ka = cv2.contourArea(cs[kids[0]])
            if not 0.07 < ka / a < 0.3 or not _square(cs[kids[0]]):
                continue
            m = cv2.moments(c)
            found.append((m["m10"] / m["m00"], m["m01"] / m["m00"], a))
    if len(found) < 4:
        return None
    # The four marks: the biggest candidates that are not on top of each other, then the four of about the same
    # size (the page's tilt changes it a little) that are farthest apart
    found.sort(key=lambda f: -f[2])
    uniq = []
    for f in found:
        if all((f[0] - u[0]) ** 2 + (f[1] - u[1]) ** 2 > f[2] for u in uniq):
            uniq.append(f)
    uniq = uniq[:8]
    if len(uniq) < 4:
        return None
    from itertools import combinations
    best, bestA = None, 0
    for q in combinations(uniq, 4):
        if q[0][2] > 3 * q[3][2]:                       # sorted biggest first
            continue
        quad = np.array([f[:2] for f in q], np.float32)
        hull = cv2.convexHull(quad).reshape(-1, 2)
        ar = cv2.contourArea(hull) if len(hull) == 4 else 0
        if ar > bestA:
            best, bestA = hull, ar
    if best is None:
        return None
    pts = best
    # Order around the center: top left, top right, bottom right, bottom left as seen in the photo
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]                 # from the left, going clockwise on screen (y runs down)
    tl = int(np.argmin(pts.sum(axis=1)))
    pts = np.roll(pts, -tl, axis=0)
    return pts


def straighten_printed(img, marks, page):
    """The page straightened square on, PX px/mm, from the four marks. `page` is the printed layout in inches:
    W, H, the marks' center offset from the edges, and the aim point (cx, cy_top) from the top left."""
    W, H, off = page["W"], page["H"], page["mark_center"]
    k = 25.4 * PX
    dst = np.float32([[off, off], [W - off, off], [W - off, H - off], [off, H - off]]) * k
    M = cv2.getPerspectiveTransform(np.float32(marks), dst)
    out = cv2.warpPerspective(img, M, (int(round(W * k)), int(round(H * k))), flags=cv2.INTER_AREA,
                              borderMode=cv2.BORDER_REPLICATE)
    return out, (page["cx"] * k, page["cy_top"] * k)


def find_black(img):
    """The black of an official face: its ellipse ((cx, cy), (axis1, axis2), angle) in the photo, or None.
    Worked out on a copy about 1500 px across, so it behaves the same for every phone's photo size."""
    k = 1500.0 / max(img.shape[:2])
    small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else img
    k = min(k, 1.0)
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    # Dark means much nearer the darkest ink than the paper (Otsu's split can take a cream backer as dark)
    lo, hi = np.percentile(gray, 3), np.percentile(gray, 90)
    _, dark = cv2.threshold(gray, float(lo + 0.35 * (hi - lo)), 255, cv2.THRESH_BINARY_INV)
    filled = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))    # fills holes and white rings
    # Every outline, inner ones too: a printed ring line round the black encloses it
    cs, _ = cv2.findContours(filled, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    best, bestA = None, 0
    for c in cs:
        a = cv2.contourArea(c)
        if a < 0.01 * gray.size or len(c) < 20:
            continue
        el = cv2.fitEllipse(c)
        ea = np.pi * el[1][0] * el[1][1] / 4
        # A round black fills its ellipse with ink. A printed ring line also makes a round outline, but it's
        # empty inside, so the ink inside it is checked, not just its outline.
        m = np.zeros_like(dark); cv2.drawContours(m, [c], -1, 255, -1)
        ink = cv2.countNonZero(cv2.bitwise_and(dark, m)) / max(a, 1)
        if ea > 0 and 0.85 < a / ea < 1.1 and ink > 0.75 and min(el[1]) / max(el[1]) > 0.6 and a > bestA:
            best, bestA = el, a
    if best is None:
        return None
    (cx, cy), (w, h), ang = best
    return ((cx / k, cy / k), (w / k, h / k), ang)


def find_sheet(img, ellipse):
    """The four corners of the sheet the black is printed on, clockwise from the photo's top left, or None when
    they aren't all in the photo (or the paper doesn't stand out from what's behind it). Worked out on a copy about
    1500 px across, from the paper just outside the black, grown out to its edges."""
    k = min(1.0, 1500.0 / max(img.shape[:2]))
    small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else img
    h, w = small.shape[:2]
    # Thin ring lines and holes would stop the paper growing out to its edges, so they're wiped first
    gray = cv2.morphologyEx(cv2.GaussianBlur(small, (5, 5), 0), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    (cx, cy), (a, b), ang = ellipse
    cx, cy, a, b = cx * k, cy * k, a * k, b * k
    t = np.deg2rad(ang)
    # The paper is what's reached from just outside the black without crossing an edge; the sheet's own edge is
    # the first one out (ring lines were wiped above)
    # Each color on its own: white paper on a cream backer differs mostly in blue
    edges = np.zeros((h, w), np.uint8)
    for ch in cv2.split(gray):
        edges |= cv2.Canny(ch, 12, 36)
    edges = cv2.dilate(edges, np.ones((5, 5), np.uint8))
    _, lab = cv2.connectedComponents((edges == 0).astype(np.uint8), connectivity=4)
    seeds = []
    for th in np.linspace(0, 2 * np.pi, 16, endpoint=False):       # all round, just outside the black
        u, v = 0.56 * a * np.cos(th), 0.56 * b * np.sin(th)
        x, y = int(cx + u * np.cos(t) - v * np.sin(t)), int(cy + u * np.sin(t) + v * np.cos(t))
        if 0 <= x < w and 0 <= y < h and lab[y, x]:
            seeds.append(lab[y, x])
    if not seeds:
        return None
    sheet = np.isin(lab, list(set(seeds))).astype(np.uint8) * 255
    cv2.ellipse(sheet, ((cx, cy), (a, b), ang), 255, -1)
    sheet = cv2.morphologyEx(sheet, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    cs, _ = cv2.findContours(sheet, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return None
    c = max(cs, key=cv2.contourArea)
    hull = cv2.convexHull(c)
    quad = None
    for eps in (0.01, 0.02, 0.03, 0.05):
        ap = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
        if len(ap) == 4:
            quad = ap.reshape(4, 2).astype(np.float32)
            break
    if quad is None or not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
        return None
    # Not a sheet: grew into the whole photo, hugs the black, or the outline isn't a four-sided shape
    area = cv2.contourArea(quad)
    if area > 0.95 * w * h or area < 1.15 * np.pi * a * b / 4 or cv2.contourArea(c) < 0.93 * area:
        return None
    m = 0.01 * max(w, h)                                             # a corner on the photo's edge is cut off
    if (quad[:, 0] < m).any() or (quad[:, 0] > w - m).any() or (quad[:, 1] < m).any() or (quad[:, 1] > h - m).any():
        return None
    ctr = quad.mean(axis=0)
    quad = quad[np.argsort(np.arctan2(quad[:, 1] - ctr[1], quad[:, 0] - ctr[0]))]
    quad = np.roll(quad, -int(np.argmin(quad.sum(axis=1))), axis=0)
    return quad / k


def square_sheet(img, quad):
    """The photo with the sheet made a rectangle again, undoing the near-side-bigger look of a photo taken at an
    angle. The sheet's real shape isn't known, so any stretch left over is taken out by straighten_face."""
    sw = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    sh = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    pad = 0.05 * max(sw, sh)                                         # a little of what's round the sheet
    dst = np.float32([[pad, pad], [pad + sw, pad], [pad + sw, pad + sh], [pad, pad + sh]])
    M = cv2.getPerspectiveTransform(np.float32(quad), dst)
    return cv2.warpPerspective(img, M, (int(sw + 2 * pad), int(sh + 2 * pad)), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_REPLICATE)


def straighten_face(img, ellipse, black_r_mm, half_mm):
    """A square around the black, straightened so the black is a circle of its real size: half_mm each side of the
    aim point. Corrects stretch from a photo taken at an angle, not the change in size from near to far."""
    (cx, cy), (a, b), ang = ellipse
    t = np.deg2rad(ang)
    R = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
    A = black_r_mm * PX * (R @ np.diag([2 / a, 2 / b]) @ R.T)        # no turn and no mirror, only the stretch undone
    side = int(round(2 * half_mm * PX))
    c0 = np.array([side / 2.0, side / 2.0])
    M = np.hstack([A, (c0 - A @ [cx, cy])[:, None]]).astype(np.float32)
    out = cv2.warpAffine(img, M, (side, side), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT,
                         borderValue=(128, 128, 128))
    return out, (side / 2.0, side / 2.0)


def find_holes(img, center, rings, bullet_mm, keep=None):
    """Suggested holes in a straightened image: [{x_mm, y_mm, n}], n > 1 when a hole looks like several bullets.
    `rings` are the printed rings (r in mm, dark): their lines are left alone, and they say where the paper should
    be black. `keep` is a mask of where holes can be (the paper, less the printing that isn't the target)."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = g.shape
    hole_px = bullet_mm * PX
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - center[0], yy - center[1]) / PX
    lines = np.zeros_like(r, bool)
    dark = np.zeros_like(r, bool)
    for rg in sorted(rings, key=lambda q: -q["r"]):              # outermost first, so the inner rings win
        inside = r < rg["r"]
        dark[inside] = bool(rg.get("dark"))
        lines |= np.abs(r - rg["r"]) < 1.3
    mask = ~lines
    if keep is not None:
        mask &= keep
    # What the paper looks like around each point, from the same kind of paper only (black from black, white from
    # white), so a hole next to the edge of the black still stands out. Lighting changes slowly, so a wide average.
    # Worked out on a quarter-size copy: it's smooth anyway, and full size would take many seconds
    q = 4
    small = lambda a: cv2.resize(a, (w // q, h // q), interpolation=cv2.INTER_AREA)
    gs, sig = small(g), hole_px * 1.5 / q
    def level(region):
        m = small((region & mask).astype(np.float32))
        num, den = cv2.GaussianBlur(gs * m, (0, 0), sig), cv2.GaussianBlur(m, (0, 0), sig)
        far = cv2.GaussianBlur(gs * m, (0, 0), sig * 4) / np.maximum(cv2.GaussianBlur(m, (0, 0), sig * 4), 1e-3)
        out = np.where(den > 0.05, num / np.maximum(den, 1e-3), far)
        return cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
    bg = np.where(dark, level(dark), level(~dark))
    diff = np.abs(g - bg)
    # A hole is a big change from the paper around it. On white it's dark; in the black it's a torn, lighter edge
    # or the backer showing through, so a smaller change counts there.
    def cut(region, floor):
        v = diff[region & mask]
        if not v.size:
            return floor
        med = float(np.median(v)); mad = float(np.median(np.abs(v - med))) + 1e-3
        return max(floor, med + 8 * mad)
    hit = ((diff > cut(~dark, 40)) & ~dark | (diff > cut(dark, 20)) & dark) & mask
    hit = cv2.morphologyEx(hit.astype(np.uint8) * 255, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # On white a hole is a solid dark disc; printed letters and lines are thin strokes. What's left after thinning
    # everything by a fifth of a hole tells them apart.
    ke = max(3, int(hole_px * 0.2)) | 1
    solid = cv2.erode(hit, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ke, ke))) > 0
    # On white a hole is a solid dark disc; printed letters and lines are thin strokes. What's left after thinning
    # everything by a fifth of a hole tells them apart.
    ke = max(3, int(hole_px * 0.2)) | 1
    solid = cv2.erode(hit, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ke, ke))) > 0
    # Ring lines were left out, which would cut a hole on a line in two or shift its center. Where a hole shows on
    # both sides of a line, the line between belongs to the hole too.
    kl = int(2 * 1.3 * PX + 5) | 1
    bridged = cv2.morphologyEx(hit, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kl, kl))) > 0
    fill = bridged & lines
    if keep is not None:
        fill &= keep
    hit = np.where(fill, 255, hit).astype(np.uint8)
    hit = cv2.morphologyEx(hit, cv2.MORPH_CLOSE, np.ones((int(hole_px / 4) | 1,) * 2, np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(hit)
    one = np.pi * (hole_px / 2) ** 2
    blobs = []
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        if area < 0.3 * one or area > 12 * one:
            continue
        if max(bw, bh) / max(1, min(bw, bh)) > 3:            # staples, pen lines, creases
            continue
        fill = area / float(bw * bh)
        if fill < 0.35:                                       # thin shapes such as an X or a 1
            continue
        ys, xs = np.nonzero(lab[y:y + bh, x:x + bw] == i)
        gy, gx = ys + y, xs + x
        on_white = ~dark[gy, gx]
        # On white a hole is darker than the paper. A staple or a glint is partly brighter, so it's left out.
        if on_white.mean() > 0.5 and (g[gy, gx][on_white] - bg[gy, gx][on_white] > 25).mean() > 0.15:
            continue
        if on_white.mean() > 0.5 and solid[gy, gx].sum() < 0.1 * one:
            continue
        if on_white.mean() > 0.5 and solid[gy, gx].sum() < 0.1 * one:
            continue
        ev = np.linalg.eigvalsh(np.cov(np.vstack([xs, ys]))) if len(xs) > 5 else np.array([1.0, 1.0])
        elong = float(np.sqrt(max(ev[1], 1e-6) / max(ev[0], 1e-6)))     # long side over short side
        # A staple is a thin bar, many times longer than wide at any angle; even two holes touching are only about
        # twice as long as wide. (The box check above misses a staple lying diagonally.)
        if elong > 3.0:
            continue
        blobs.append((cen[i][0], cen[i][1], area, elong))
    if not blobs:
        return []
    # What one hole measures in this photo: the middle of the blobs near a bullet's size
    singles = [b[2] for b in blobs if 0.4 * one < b[2] < 2.0 * one and b[3] < 1.2]
    per = float(np.median(singles)) if singles else one
    # Each hole's center: the spot where a disc the size of one hole covers the most of it and the least of the
    # clean white paper around it. That keeps a hole that's half on the black, where it barely shows, or half
    # under a ring line, from being pulled toward the half that shows.
    R = max(2, int(round(np.sqrt(per / np.pi))))
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * R + 1, 2 * R + 1)).astype(np.float32)
    hitb = hit > 0
    vote = np.where(hitb, 1.0, np.where(mask & ~dark, -1.0, np.where(mask, -0.3, 0.0))).astype(np.float32)
    out = []
    for x, y, area, elong in blobs:
        cnt = int(round(area / per)) if area > 1.7 * per else 1
        if cnt == 1:
            x0, y0 = max(0, int(x) - 2 * R), max(0, int(y) - 2 * R)
            x1, y1 = min(w, int(x) + 2 * R + 1), min(h, int(y) + 2 * R + 1)
            sc = cv2.filter2D(vote[y0:y1, x0:x1], -1, disc, borderType=cv2.BORDER_CONSTANT)
            yy0, xx0 = np.unravel_index(int(np.argmax(sc)), sc.shape)
            x, y = x0 + xx0, y0 + yy0
            # Much of the hole outside that disc: it's two bullets nearly on top of each other
            win = hitb[y0:y1, x0:x1].copy()
            cv2.circle(win.view(np.uint8), (int(xx0), int(yy0)), R + 1, 0, -1)
            if win.sum() > 0.3 * per and elong > 1.2:
                cnt = 2
        out.append({"x_mm": round((x - center[0]) / PX, 1), "y_mm": round((center[1] - y) / PX, 1), "n": max(1, cnt)})
    return out


def page_keep(shape, page):
    """Where holes can be on a printed page: inside the margin, less the heading and the scale bar bands."""
    h, w = shape[:2]
    k = 25.4 * PX
    keep = np.zeros((h, w), bool)
    keep[int(page["top"] * k):int(h - page["bottom"] * k), int(page["margin"] * k):int(w - page["margin"] * k)] = True
    return keep


def face_keep(img, center, half_mm, rings=None):
    """Where holes can be on an official face: the paper, found as what's not the backer around it, less the ring
    numbers printed across the middle and up and down it (a hole there has to be added by hand)."""
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - center[0], yy - center[1]) / PX
    paper = (hsv[..., 1] < 60) & (hsv[..., 2] > 120)
    keep = paper | (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 100)
    keep = cv2.morphologyEx(keep.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)) > 0
    keep &= r < half_mm
    inner = 0.0
    xc, yc = int(center[0]), int(center[1])
    for rg in sorted(rings or [], key=lambda q: q["r"]):
        if str(rg["score"]) == "X":                     # no official face prints a number in the X ring
            inner = rg["r"]
            continue
        mid, half = (inner + rg["r"]) / 2, min(6.0, (rg["r"] - inner) * 0.4)
        for sx in (-1, 1):
            x0, x1 = int(center[0] + (sx * mid - half) * PX), int(center[0] + (sx * mid + half) * PX)
            y0, y1 = int(center[1] - 4.5 * PX), int(center[1] + 4.5 * PX)
            keep[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
            keep[max(0, x0 - xc + yc):max(0, x1 - xc + yc), max(0, y0 - yc + xc):max(0, y1 - yc + xc)] = False
        inner = rg["r"]
    return keep


def _jpeg_data_url(img, quality=80):
    import base64
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def scan(data, faces, printed, face_key=None, bullet_mm=None):
    """Everything the Paper target tab needs from one photo.
    `printed(code)` gives (page, rings) for the app's own code (page as in straighten_printed, with top, bottom and
    margin bands; rings with r in mm, score and dark), or None if the code doesn't make sense.
    Without the code, `face_key` names the official face. Raises ValueError with a message for the person."""
    img = decode_image(data)
    taken = photo_date(data)
    marks = find_marks(img)
    code, marks = read_code(img, marks) if marks is not None else (None, None)
    if code:
        got = printed(code)
        if not got:
            raise ValueError("The target's code couldn't be used. Pick the target face instead.")
        page, rings = got
        out, center = straighten_printed(img, marks, page)
        keep = page_keep(out.shape, page)
        kind, bullet = "printed", bullet_mm or code["cal"] * 25.4
        face_key = code["face"]
    else:
        face = faces.get(face_key or "")
        if not face:
            raise ValueError("This isn't a target printed by the app, or its corner squares and code aren't all in the "
                             "photo. Pick the target face.")
        rings = sorted(({"r": r["r"], "score": r["score"], "dark": bool(r.get("dark"))} for r in face["rings"]),
                       key=lambda r: r["r"])
        dark = [r["r"] for r in rings if r["dark"]]
        if not dark:
            raise ValueError("This face has no black to measure from.")
        el = find_black(img)
        if el is None:
            raise ValueError("The black wasn't found. Take the photo square on, with the whole black in it.")
        quad = find_sheet(img, el)
        if quad is not None:                  # a photo taken at an angle: the sheet's corners put it square first
            img = square_sheet(img, quad)
            el = find_black(img)
            if el is None:
                raise ValueError("The black wasn't found. Take the photo square on, with the whole black in it.")
        half = max(dark) * 2.3
        out, center = straighten_face(img, el, max(dark), half)
        keep = face_keep(out, center, half, rings)
        code, kind, bullet = None, "face", bullet_mm or 7.82
    holes = find_holes(out, center, rings, bullet, keep)
    return {"kind": kind, "face": face_key, "taken": taken, "code": code, "rings": rings, "px_per_mm": PX,
            "center": [round(center[0], 1), round(center[1], 1)], "size": [out.shape[1], out.shape[0]],
            "image": _jpeg_data_url(out), "holes": holes}
