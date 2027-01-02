"""Finds new bullet holes in stills from a fixed camera near the target. NumPy only, so it runs in Termux.

Every still is straightened to a square-on view of the target (Plane), lined up with the reference picture (the paper
moves in the wind), and compared with it. What has changed, is about the size of a bullet, and is still there on the
next look is a new hole. Positions are mm from the center, x to the right and y up, as in the reloading app."""
import numpy as np

MAX_SIDE = 700           # px across the straightened view: a .224 hole is still 7 px or more on a 21 in face, and a look is about 1.5x quicker than at 900
MIN_FIT = 0.75           # a still whose printing matches the reference less than this is skipped
MAX_PX = 3.6             # px per mm, at most


def homography(src, dst):
    """The 3x3 matrix taking four src points to four dst points. ValueError if three are in a line."""
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    A, b = np.array(A, float), np.array(b, float)
    if np.linalg.matrix_rank(A) < 8:
        raise ValueError("The four points don't make a usable shape")
    return np.append(np.linalg.lstsq(A, b, rcond=None)[0], 1).reshape(3, 3)        # exact for four points, best fit for more


def refine_points(gray, points, rings):
    """Snaps four rough taps (top, right, bottom, left of the black's edge) onto the printed target. A finger is a
    few percent off, which moves every score. The black's edge and the black ring lines outside it are sharp, so
    they are found all the way round and the mapping is fitted to them: each found point must lie at its ring's
    radius, which doesn't depend on which way the target is turned, so the taps' sideways errors don't creep in.
    The taps only settle the turn. `rings` is [{r, dark}]. Returns four points; the taps themselves if too little is found."""
    R = max(r["r"] for r in rings if r["dark"])
    lines = sorted(r["r"] for r in rings if not r["dark"] and r["r"] > R)
    src = [(0, R), (R, 0), (0, -R), (-R, 0)]
    taps = np.array([tuple(map(float, p)) for p in points])
    H = homography(src, taps)
    hgt, wid = gray.shape
    angles = np.deg2rad(np.arange(0, 360, 10.0))
    for scale in (1.0, 0.35):
        found = []                                              # (x, y, true radius)
        gaps = np.diff([R] + lines)
        for k, rk in enumerate([R] + lines):
            half = (0.25 * R if k == 0 else 0.35 * gaps[k - 1] if k <= len(gaps) else 0.2 * R) * scale
            half = min(half, 0.3 * (gaps[k] if k < len(gaps) else 1e9), 0.3 * (gaps[k - 1] if k else 1e9)) if k else half
            for th in angles:
                t = np.linspace(rk - half, rk + half, 61)
                q = H @ np.stack([t * np.cos(th), t * np.sin(th), np.ones_like(t)])
                x, y = q[0] / q[2], q[1] / q[2]
                if x.min() < 2 or y.min() < 2 or x.max() > wid - 3 or y.max() > hgt - 3:
                    continue
                v = np.convolve(sample(gray, x.astype(np.float32), y.astype(np.float32)), np.ones(5) / 5, "same")[2:-2]
                tt = t[2:-2]
                if k == 0:                                        # black inside, paper outside: the brightness rises
                    d = np.diff(v)
                    i = int(np.argmax(d))
                    ok, at = d[i] > 1.0 and 0 < i < len(d) - 1, (tt[i] + tt[i + 1]) / 2
                else:                                             # a dark line on paper
                    i = int(np.argmin(v))
                    ok, at = np.median(v) - v[i] > 15 and 0 < i < len(v) - 1, tt[i]
                if ok:
                    f = H @ np.array([at * np.cos(th), at * np.sin(th), 1.0])
                    found.append((f[0] / f[2], f[1] / f[2], rk, float(d[i]) if k == 0 else 0.0))
        if len(found) < 12:
            return [tuple(p) for p in taps]
        edge = [f[3] for f in found if f[3]]
        if edge:                                                  # weak edge readings are shadows and numbers, not the black
            cut = 0.4 * np.median(edge)
            found = [f for f in found if f[3] == 0.0 or f[3] > cut]
        P = np.array([f[:2] for f in found])
        rad = np.array([f[2] for f in found])
        def resid(hv):
            M = np.append(hv, 1.0).reshape(3, 3)
            try:
                m = np.linalg.inv(M) @ np.vstack([P.T, np.ones(len(P))])
            except np.linalg.LinAlgError:
                return np.full(len(P) + 8, 1e3)
            u = np.hypot(m[0] / m[2], m[1] / m[2]) - rad
            tp = M @ np.vstack([np.array(src).T, np.ones(4)])
            tap = (tp[:2] / tp[2] - taps.T).T.ravel() * 0.03      # 30 px off the tap costs as much as 1 mm off a ring
            return np.concatenate([u, tap])
        hv, lam = H.ravel()[:8] / H[2, 2], 1e-3
        keep = np.ones(len(P), bool)
        for it in range(40):
            r0 = resid(hv)
            J = np.empty((len(r0), 8))
            for j in range(8):
                e = max(abs(hv[j]) * 1e-6, 1e-9)
                d = np.zeros(8); d[j] = e
                J[:, j] = (resid(hv + d) - resid(hv - d)) / (2 * e)
            w = np.ones(len(r0)); w[:len(P)] = keep
            A, g = J.T @ (J * w[:, None]), J.T @ (r0 * w)
            step = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-12), -g)
            if np.sum(w * resid(hv + step) ** 2) < np.sum(w * r0 ** 2):
                hv, lam = hv + step, lam * 0.3
            else:
                lam *= 5
            if it == 12:                                          # drop what doesn't fit: a shadow, a number, a hole
                u = np.abs(resid(hv)[:len(P)])
                keep = u < max(1.0, 3 * 1.48 * np.median(u))
            if np.abs(step / np.maximum(np.abs(hv), 1e-9)).max() < 1e-9:
                break
        H = np.append(hv, 1.0).reshape(3, 3)
    q = H @ np.vstack([np.array(src).T, np.ones(4)])
    out = np.array([(q[0, i] / q[2, i], q[1, i] / q[2, i]) for i in range(4)])
    r_px = np.mean(np.hypot(*(taps - taps.mean(0)).T))
    if not np.isfinite(out).all() or np.abs(out - taps).max() > 0.18 * r_px:           # strayed too far: the taps were nowhere near
        return [tuple(p) for p in taps]
    return [(float(x), float(y)) for x, y in out]


class Plane:
    """Where the target is in the picture, from the top, right, bottom and left of the black's edge. Four points
    fix the camera's angle exactly, which a center and a radius would not."""

    def __init__(self, points, black_r, view_r):
        R = black_r
        self.to_img = homography([(0, R), (R, 0), (0, -R), (-R, 0)], points)      # mm -> picture
        self.view_r = float(view_r)
        self.px = min(MAX_PX, MAX_SIDE / (2 * self.view_r))
        self.side = int(2 * self.view_r * self.px)
        ax = (np.arange(self.side) + 0.5) / self.px - self.view_r
        self.X, self.Y = np.meshgrid(ax.astype(np.float32), -ax.astype(np.float32))

    def to_px(self, x, y):
        return (x + self.view_r) * self.px - 0.5, (self.view_r - y) * self.px - 0.5

    def to_mm(self, i, j):
        return (i + 0.5) / self.px - self.view_r, self.view_r - (j + 0.5) / self.px

    def straighten(self, gray, move=None, at=None):
        """The square-on view. `move` is the paper's movement since the reference (see register); `at` picks out
        some of the points."""
        X, Y = at or (self.X, self.Y)
        if move is not None:
            a, b, c, d, e, f = move
            X, Y = X + a + b * X + c * Y, Y + d + e * X + f * Y
        H = self.to_img.astype(np.float32)
        w = H[2, 0] * X + H[2, 1] * Y + H[2, 2]
        return sample(gray, (H[0, 0] * X + H[0, 1] * Y + H[0, 2]) / w, (H[1, 0] * X + H[1, 1] * Y + H[1, 2]) / w)


def sample(a, x, y):
    """Bilinear lookup; outside the picture takes the nearest edge."""
    h, w = a.shape
    x, y = np.clip(x, 0, w - 1.001), np.clip(y, 0, h - 1.001)
    x0, y0 = x.astype(np.int32), y.astype(np.int32)
    fx, fy = x - x0, y - y0
    i, f = y0 * w + x0, a.ravel()
    return ((f[i] * (1 - fx) + f[i + 1] * fx) * (1 - fy) + (f[i + w] * (1 - fx) + f[i + w + 1] * fx) * fy).astype(np.float32)


def box(a, r):
    """Mean over a (2r+1) square."""
    if r < 1:
        return a
    for ax in (0, 1):
        p = np.pad(a, [(r + 1, r) if k == ax else (0, 0) for k in (0, 1)], mode="edge")
        c = np.cumsum(p, axis=ax, dtype=np.float32)                  # twice as fast as float64, and off by 0.005 at most
        n = a.shape[ax]
        hi, lo = [slice(None)] * 2, [slice(None)] * 2
        hi[ax], lo[ax] = slice(2 * r + 1, 2 * r + 1 + n), slice(0, n)
        a = (c[tuple(hi)] - c[tuple(lo)]) / np.float32(2 * r + 1)
    return a


def detail(a, r):
    """The picture with its lighting taken out: log brightness less its surroundings'."""
    L = np.log(a + 10)
    return L - box(L, r)


class Register:
    """How the paper has moved since the reference, as (a, b, c, d, e, f): x += a + bx + cy, y += d + ex + fy, in mm.
    Gauss-Newton on detail() so sun and shade don't pull it about, coarse to fine, on a grid of points near printed
    edges. Points that don't fit (new holes, a fly) are left out."""
    LEVELS = ((14, 9), (5, 6), (1, 3))                      # blur, and every how many px

    def __init__(self, plane, ref):
        self.plane, self.levels = plane, []
        D = detail(ref, int(12 * plane.px))
        R = plane.view_r
        for r, step in self.LEVELS:
            B = box(D, r)
            gy, gx = np.gradient(B)
            s = (slice(step, -step, step),) * 2
            gx, gy, X, Y = gx[s] * plane.px, -gy[s] * plane.px, plane.X[s], plane.Y[s]
            g = np.hypot(gx, gy)
            on = g > np.percentile(g, 60)
            gx, gy, X, Y = (v[on] for v in (gx, gy, X, Y))
            J = np.stack([gx, gx * X / R, gx * Y / R, gy, gy * X / R, gy * Y / R, np.ones_like(X)], -1)
            self.levels.append((r, X, Y, B[s][on], J))
        # picture px per mm, to blur the picture as much as the reference was
        h, w = ref.shape
        p = np.array([[0, 10, 0], [0, 0, 10], [1, 1, 1]], float)
        q = plane.to_img @ p
        q = q[:2] / q[2]
        self.scale = float(np.sqrt(abs(np.linalg.det(q[:, 1:] - q[:, :1]))) / 10)

    def __call__(self, gray, start=None):
        """(movement, fit): fit is how well the printing lines up afterwards, 1 at best. Tried from no movement and
        from the last one, since paper swings back as often as it drifts."""
        D, best = detail(gray, int(12 * self.scale)), (None, -1.0)
        blurred = [box(D, int(round(l[0] * self.scale / self.plane.px))) for l in self.levels]
        for m in [np.zeros(6)] + ([np.array(start, float)] if start is not None else []):
            m = self._fit(blurred, m)
            _, X, Y, want, _ = self.levels[-1]
            got = self.plane.straighten(blurred[-1], m, (X, Y))
            q = float(np.corrcoef(got, want)[0, 1])
            if q > best[1]:
                best = (m, q)
            if q > 0.9:
                break
        return best

    def _fit(self, blurred, m):
        R = self.plane.view_r
        for (r, X, Y, want, J), C in zip(self.levels, blurred):
            for _ in range(10):
                e = self.plane.straighten(C, m, (X, Y)) - want
                e0 = e - np.median(e)
                lim = max(0.02, 2.5 * 1.48 * float(np.median(np.abs(e0))))
                w = np.maximum(0, 1 - (e0 / lim) ** 2) ** 2                # Tukey's weights
                A = (J * w[:, None]).T @ J
                A = A.astype(np.float64) + np.eye(7) * (1e-4 * np.trace(A) / 7 + 1e-9)
                d = np.linalg.solve(A, (J * w[:, None]).T @ e0)[:6]
                d[[1, 2, 4, 5]] /= R
                m = m - d
                if np.abs(d[[0, 3]]).max() < 0.01 and np.abs(d[[1, 2, 4, 5]]).max() * R < 0.02:
                    break
        return m


def spots(mask):
    """Connected areas of a mask, as (row, column) index arrays."""
    h, w = mask.shape
    todo, out = set(np.flatnonzero(mask).tolist()), []
    while todo:
        stack, got = [todo.pop()], []
        while stack:
            i = stack.pop()
            got.append(i)
            for j in (i - 1, i + 1, i - w, i + w, i - w - 1, i - w + 1, i + w - 1, i + w + 1):
                if j in todo:
                    todo.discard(j)
                    stack.append(j)
        got = np.array(got)
        out.append((got // w, got % w))
    return out


def erode_dilate(m):
    """Clears specks and hairlines: a 3x3 opening."""
    n = box(m.astype(np.float32), 1) > 0.99
    return box(n.astype(np.float32), 1) > 0.05


def three_classes(c):
    """Two brightness cuts that split a picture into black, mid (a wall, a board) and paper; None if it can't."""
    hist = np.histogram(c, bins=64, range=(0, 256))[0].astype(np.float64)
    p, m = hist / hist.sum(), np.arange(64) + 0.5
    w0, mu0 = np.cumsum(p), np.cumsum(p * m)
    best, cuts = -1.0, None
    for a in range(1, 62):
        for b in range(a + 1, 63):
            w1, w2 = w0[b] - w0[a], 1 - w0[b]
            if w0[a] < 0.01 or w1 < 0.01 or w2 < 0.01:
                continue
            m0, m1, m2 = mu0[a] / w0[a], (mu0[b] - mu0[a]) / w1, (mu0[-1] - mu0[b]) / w2
            v = w0[a] * w1 * w2 * ((m0 - m1) ** 2 + (m1 - m2) ** 2 + (m0 - m2) ** 2)
            if v > best:
                best, cuts = v, ((a + 1) * 4.0, (b + 1) * 4.0)
    return cuts


def paper_mask(ref, plane, black_r):
    """Where the paper is in the straightened view (True), so the wall, board and anything else around it is never
    searched. Everything brighter than the wall counts as paper, and the rings and the black inside it are filled in.
    Returns all True when the paper can't be told from its surroundings."""
    c = box(ref, 1)[1::3, 1::3]
    n = c.shape[0]
    cuts = three_classes(c)
    t2 = cuts[1] if cuts else None
    allow = np.ones(ref.shape, bool)
    if t2 is None:
        return allow
    paper = c > t2
    ax = (np.arange(n) + 0.5) * 3 / plane.px - plane.view_r
    rr = np.hypot(ax[None, :], -ax[:, None])
    band = (rr > 1.1 * black_r) & (rr < 1.3 * black_r)
    core = rr <= 1.05 * black_r
    if paper[band].mean() < 0.6:                 # the paper should surround the black
        return allow
    paper |= core                                # the black and what's inside it are always paper, so shade on the paper can't let the outside flood in
    # what the outside of the paper reaches from the edge of the view; everything else is paper, or inside it
    outside = np.zeros_like(paper)
    outside[0, :] = outside[-1, :] = outside[:, 0] = outside[:, -1] = True
    outside &= ~paper
    for _ in range(n):
        q = np.pad(outside, 1)
        grown = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & ~paper
        if (grown == outside).all():
            break
        outside = grown
    inner = ~outside
    # Open by about 30 mm: a strip of bright wall or board touching the paper, narrower than that, is cut off. Then keep 2
    # coarse px (a few mm) off the paper's edge.
    R = max(3, int(round(30 * plane.px / 3)))
    eroded = box(inner.astype(np.float32), R) > 1 - 0.5 / (2 * R + 1) ** 2
    inner = box(eroded.astype(np.float32), R - 2) > 0.5 / (2 * R - 3) ** 2
    keep = np.zeros_like(inner)                                 # only the piece that holds the middle of the target
    keep[n // 2 - 3:n // 2 + 4, n // 2 - 3:n // 2 + 4] = True
    keep &= inner
    for _ in range(n):
        q = np.pad(keep, 1)
        grown = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & inner
        if (grown == keep).all():
            break
        keep = grown
    inner = keep
    full = np.kron(inner, np.ones((3, 3), bool))[:ref.shape[0], :ref.shape[1]]
    out = np.zeros(ref.shape, bool)
    out[:full.shape[0], :full.shape[1]] = full
    return out if out[int(ref.shape[0] / 2), int(ref.shape[1] / 2)] else allow


def find_black(gray):
    """Finds the target's black disc in a picture, with no taps. Returns the top, right, bottom and left of its edge as
    four (x, y) points in picture pixels, taking the phone to be upright, or None when nothing disc-like is found.
    The points only need to be close: refine_points snaps them onto the printed rings."""
    h, w = gray.shape
    k = max(1, w // 400)
    c = gray[:h // k * k, :w // k * k].reshape(h // k, k, w // k, k).mean(axis=(1, 3))
    cuts = three_classes(c)
    if not cuts:
        return None
    dark = c < cuts[0]                                                  # the black, apart from the wall and the paper
    n0, n1 = dark.shape
    # the middle of the densest dark patch is on the black (a line or a shadow's edge is too thin to win); a patch that
    # runs off the edge of the picture is a shadow or the wall, so it is set aside and the next one is tried
    r = max(4, int(0.04 * n1))
    closed = box(dark.astype(np.float32), 2) > 0.5                      # the printed ring lines and numbers don't split it
    left = dark.copy()
    region = None
    for _ in range(5):
        dens = box(left.astype(np.float32), r) * left
        y0, x0 = np.unravel_index(int(np.argmax(dens)), dens.shape)
        if dens[y0, x0] < 0.6:
            return None
        got = np.zeros_like(closed)
        got[y0, x0] = True
        for _ in range(max(n0, n1)):
            q = np.pad(got, 1)
            grown = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & closed
            if (grown == got).all():
                break
            got = grown
        if not (got[0, :].any() or got[-1, :].any() or got[:, 0].any() or got[:, -1].any()):
            region = got
            break
        left &= ~box(got.astype(np.float32), 1).astype(bool)
    if region is None:
        return None
    outside = np.zeros_like(region)                                     # fill in the white bull and the holes
    outside[0, :] = outside[-1, :] = outside[:, 0] = outside[:, -1] = True
    outside &= ~region
    for _ in range(max(n0, n1)):
        q = np.pad(outside, 1)
        grown = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & ~region
        if (grown == outside).all():
            break
        outside = grown
    disc = ~outside
    area = disc.sum()
    if not 0.03 * n0 * n1 < area < 0.6 * n0 * n1:
        return None
    yy, xx = np.nonzero(disc)
    cx, cy = xx.mean(), yy.mean()
    cov = np.cov(np.vstack([xx - cx, yy - cy]))
    ev, U = np.linalg.eigh(cov)
    if ev[0] <= 0 or np.sqrt(ev[0] / ev[1]) < 0.45:                     # much flatter than a disc seen from a sane angle
        return None
    a, b = 2 * np.sqrt(ev[1]), 2 * np.sqrt(ev[0])
    if not 0.85 < area / (np.pi * a * b) < 1.15:                        # not an ellipse: a shadow, a board's edge
        return None
    A = U @ np.diag([1 / b ** 2, 1 / a ** 2]) @ U.T                    # U's columns run from the short axis to the long
    out = []
    for d in ((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)):       # top, right, bottom, left in the picture
        d = np.array(d)
        t = 1 / np.sqrt(d @ A @ d)
        out.append(((cx + 0.5 + t * d[0]) * k, (cy + 0.5 + t * d[1]) * k))
    return out


class Detector:
    def __init__(self, plane, bullet_mm, confirm=2, black_r=None):
        self.plane, self.bullet, self.black_r = plane, bullet_mm, black_r
        self.hole = bullet_mm * plane.px                     # px across
        self.confirm = confirm
        self.ref = self.move = None
        self.paper = None
        self.fit = self.change_mean = self.candidates = self.change_map = None
        self.frames, self.pending, self.stale = [], [], 0
        self.inside = np.hypot(plane.X, plane.Y) <= plane.view_r      # the corners of the square view are past the last ring
        self.known = np.zeros((plane.side,) * 2, bool)       # where there are holes already
        r = self.hole / 2
        k = int(np.ceil(r))
        yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
        self.disc = (np.hypot(xx, yy) <= r).astype(np.float32)

    def start(self, grays):
        """Takes the reference from a few stills. Holes already in the paper are part of it and never count."""
        first = self.plane.straighten(grays[0])
        reg = Register(self.plane, first)
        fits = [(g,) + reg(g) for g in grays[1:]]
        lined = [first] + [self.plane.straighten(g, m) for g, m, q in fits if q > MIN_FIT]
        self.ref = np.median(lined, axis=0).astype(np.float32)
        self.register = Register(self.plane, self.ref)
        if self.black_r:
            self.paper = paper_mask(self.ref, self.plane, self.black_r)
            self.inside = self.inside & self.paper
        self.frames, self.pending, self.move, self.stale = [], [], None, 0

    def look(self, gray):
        """One still. Returns {state, holes: [(x_mm, y_mm)], view}; state is 'ok', or 'blocked' while something big
        is in the way or the camera has been knocked."""
        self.move, self.fit = self.register(gray, self.move)
        self.change_mean = self.candidates = None
        if self.fit < MIN_FIT:                                   # this still can't be lined up: leave it out
            self.move = None
            return {"state": "blocked", "holes": [], "view": self.plane.straighten(gray)}
        view = self.plane.straighten(gray, self.move)
        self.frames = (self.frames + [view])[-3:]
        if len(self.frames) < 3:
            return {"state": "ok", "holes": [], "view": view}
        now = np.median(self.frames, axis=0).astype(np.float32)
        change, hidden, now = self._changes(now)
        self.change_mean = float(change.mean())
        self.change_map = change
        if change.mean() > 0.04:
            self.pending = []
            return {"state": "blocked", "holes": [], "view": view}
        cands, other = self._holes(change, hidden)
        self.candidates = len(cands)
        kept = []
        for c in cands:
            was = next((p for p in self.pending if np.hypot(p[0] - c[0], p[1] - c[1]) < 0.4 * self.hole), None)
            kept.append((c[0], c[1], was[2] + 1 if was else 1))
        new = [p for p in kept if p[2] >= self.confirm]
        self.pending = [p for p in kept if p[2] < self.confirm]
        for x, y, _ in new:
            self._adopt(now, x, y)
        # Light drifts through a string. The reference follows it slowly, but never where something may be a hole.
        if not self.pending and not new:
            calm = ~(box(change.astype(np.float32), 3) > 0)
            self.ref[calm] += 0.1 * (now[calm] - self.ref[calm])
            # A change that isn't a hole (a shadow's edge, a lifted corner) and stays is taken in after a while
            self.stale = self.stale + 1 if other.any() else 0
            if self.stale >= 8:
                near = box(other.astype(np.float32), 3) > 0
                self.ref[near] = now[near]
                self.stale = 0
        return {"state": "ok", "holes": [self.plane.to_mm(x, y) for x, y, _ in new], "view": view}

    def _adopt(self, now, x, y):
        """Makes a found hole part of the reference, so it isn't found again."""
        n = self.plane.side
        k = int(np.ceil(self.hole * 1.1))
        x0, x1, y0, y1 = max(0, int(x) - k), min(n, int(x) + k + 2), max(0, int(y) - k), min(n, int(y) + k + 2)
        self.ref[y0:y1, x0:x1] = now[y0:y1, x0:x1]
        yy, xx = np.mgrid[y0:y1, x0:x1]
        self.known[y0:y1, x0:x1] |= np.hypot(xx - x, yy - y) <= self.hole / 2

    def _changes(self, now):
        """(mask of what changed, pixels where a change couldn't be seen, `now` in the reference's light)."""
        a, b = box(self.ref, 1), box(now, 1)
        dark = a < (np.percentile(a[::7, ::7], 5) + np.percentile(a[::7, ::7], 95)) / 2
        light = self._light(a, b, dark)
        now, b = now / light, b / light
        # Edges never line up perfectly. A pixel counts only when it's outside the range of the reference around it.
        lo, hi = a.copy(), a.copy()
        p = np.pad(a, 1, mode="edge")
        n = a.shape[0]
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                q = p[dy:dy + n, dx:dx + n]
                np.minimum(lo, q, lo)
                np.maximum(hi, q, hi)
        d, raw = np.maximum(lo - b, b - hi), np.abs(b - a)
        cut = np.empty_like(a)
        for where, floor in ((dark, 9.0), (~dark, 20.0)):
            v = raw[where][::13]
            cut[where] = max(floor, 6 * float(np.median(v)) if v.size else floor)
        return erode_dilate(d > cut) & self.inside, hi - lo > cut, now

    def _light(self, a, b, dark):
        """How much brighter each place is than in the reference: the middle value of the change around it, which a
        hole is too small to sway and a shadow's slope passes through. Black and white paper apart, since glare
        lifts the black more."""
        q = max(2, int(self.hole / 3.5))
        n = a.shape[0] // q
        small = lambda v: v[:n * q, :n * q].reshape(n, q, n, q).mean((1, 3))
        A, B, D = small(a), small(b), small(dark.astype(np.float32))
        ratio, out = (B + 4) / (A + 4), np.empty_like(a)
        g = (np.arange(a.shape[0], dtype=np.float32) + 0.5) / q - 0.5
        GX, GY = np.meshgrid(g, g)
        maps = []
        for part in (D > 0.95, D < 0.05):
            v = np.pad(np.where(part, ratio, np.inf), 4, constant_values=np.inf)
            w = np.sort(np.lib.stride_tricks.sliding_window_view(v, (9, 9)).reshape(n, n, 81), -1)
            k = np.isfinite(w).sum(-1)
            m = np.take_along_axis(w, (k // 2)[..., None], -1)[..., 0]
            maps.append(np.where((k > 8) & np.isfinite(m), m, np.nan))
        for where, m, other in ((dark, maps[0], maps[1]), (~dark, maps[1], maps[0])):
            m = np.where(np.isnan(m), other, m)              # a white number in the black has the black's light
            m = np.where(np.isnan(m), 1, m).astype(np.float32)
            out[where] = sample(m, GX[where], GY[where])
        return out

    def _holes(self, change, hidden):
        """Places where a bullet-sized disc explains the change: ([(x, y)], mask of changes that aren't holes)."""
        one, out, other = self.disc.sum(), [], np.zeros_like(change)
        k, n = self.disc.shape[0] // 2, self.plane.side
        # A printed line across a hole cuts the change in two, so pieces with a small gap are taken together
        for ys, xs in spots(box(change.astype(np.float32), max(1, int(0.17 * self.hole))) > 0):
            real = change[ys, xs]
            ys, xs = ys[real], xs[real]
            if len(ys) < 0.2 * one:
                continue
            y0, x0 = max(0, ys.min() - 2 * k), max(0, xs.min() - 2 * k)
            y1, x1 = min(n, ys.max() + 2 * k + 1), min(n, xs.max() + 2 * k + 1)
            if len(ys) > 8 * one or max(y1 - y0, x1 - x0) > 14 * k:
                other[ys, xs] = True
                continue
            left = np.zeros((y1 - y0, x1 - x0), np.float32)
            left[ys - y0, xs - x0] = 1
            left[self.known[y0:y1, x0:x1]] = 0           # a change inside an old hole is only a flap of paper
            # A disc gains by covering change and loses by covering paper that hasn't changed. Over a printed line,
            # where a change can't be seen, it loses nothing, nor over an old hole: a bullet that clips one only changes the part that was still paper.
            cost = np.where(left > 0, 0, np.where((self.known | hidden)[y0:y1, x0:x1], 0, 0.5)).astype(np.float32)
            got = []
            while len(got) < 4:
                cover, loss = disc_sum(left, self.disc), disc_sum(cost, self.disc)
                s = cover - loss
                best = s.max()
                j, i = np.unravel_index(int(np.argmax(s)), s.shape)
                if cover[j, i] < (0.25 if not got else 0.45) * one or best < 0.15 * one:
                    break
                yy, xx = np.nonzero(s > best - 0.04 * one)          # the middle of the equally good places
                near = np.hypot(yy - j, xx - i) < k
                j, i = yy[near].mean(), xx[near].mean()
                got.append((i + x0, j + y0))
                gy, gx = np.mgrid[0:left.shape[0], 0:left.shape[1]]
                left[np.hypot(gx - i, gy - j) < 1.3 * self.hole / 2] = 0
            if got:
                out += got
            else:
                other[ys, xs] = True
        return out, other


def disc_sum(a, disc):
    k = disc.shape[0] // 2
    w = np.lib.stride_tricks.sliding_window_view(np.pad(a, k), disc.shape)
    return np.tensordot(w, disc, axes=([2, 3], [0, 1]))
