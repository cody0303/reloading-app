"""Made-up stills of a target being shot, to test the detector and try the page without a range. A camera low and to
one side, paper moving in the wind, changing light, a moving shadow, noise, JPEG, and ragged holes of uneven size."""
import io
import numpy as np
from detect import sample, homography

TEX = 4.0                       # px per mm of the drawn target


class Scene:
    def __init__(self, face, bullet_mm=5.69, size=(2016, 1512), seed=1, wind=1.0, light=0.15, shadow=False, noise=4.0,
                 angle=25, black_contrast=45):
        self.rng = np.random.default_rng(seed)
        self.bullet, self.wind, self.light, self.shadow, self.noise = bullet_mm, wind, light, shadow, noise
        self.contrast = black_contrast
        rings = sorted(face["rings"], key=lambda r: -r["r"])
        self.black = max(r["r"] for r in rings if r["dark"])
        half = self.half = max(rings[0]["r"] * 1.12, self.black * 1.6)
        n = int(2 * half * TEX)
        ax = (np.arange(n) + 0.5) / TEX - half
        self.x, self.y = np.meshgrid(ax.astype(np.float32), -ax.astype(np.float32))
        d = np.hypot(self.x, self.y)
        t = np.full((n, n), 212, np.float32)
        t[d < self.black] = 42
        for r in rings:                                                 # ring lines and numbers
            t[np.abs(d - r["r"]) < 0.4] = 165 if r["r"] < self.black else 60
            for s in (-1, 1) if r["r"] > 20 else ():                   # no numbers in the X ring, as on real faces
                t[(np.abs(self.x - s * (r["r"] - 7)) < 2) & (np.abs(self.y) < 4)] = 165 if r["r"] <= self.black else 60
        t += self._smooth(n, 60) * 5 + self.rng.normal(0, 2, t.shape).astype(np.float32)     # paper grain
        self.tex, self.holes, self.k = t, [], 0
        self.w, self.h = size
        self.cam = self._camera(angle)

    def _smooth(self, n, cell):
        g = self.rng.normal(0, 1, (n // cell + 3,) * 2).astype(np.float32)
        u = np.linspace(0, g.shape[0] - 2, n, dtype=np.float32)
        X, Y = np.meshgrid(u, u)
        return sample(g, X, Y)

    def _camera(self, angle):
        """mm on the target -> picture, for a camera `angle` degrees below and half that to the side."""
        a, b = np.deg2rad(angle), np.deg2rad(angle / 2)
        dist = self.half * 3.2
        eye = dist * np.array([np.sin(b), -np.sin(a), np.cos(a) * np.cos(b)])
        f = -eye / np.linalg.norm(eye)
        right = np.cross(f, [0, 1, 0]); right /= np.linalg.norm(right)
        up = np.cross(right, f)
        zoom = 0.42 * min(self.w, self.h) * dist / self.half
        def see(x, y):
            p = np.array([x, y, 0]) - eye
            return self.w / 2 + zoom * (p @ right) / (p @ f), self.h / 2 - zoom * (p @ up) / (p @ f)
        self.see = see
        R = self.black
        self.points = [see(0, R), see(R, 0), see(0, -R), see(-R, 0)]
        return homography([(0, R), (R, 0), (0, -R), (-R, 0)], self.points)

    def shoot(self, x, y):
        rng, d = self.rng, np.hypot(self.x - x, self.y - y)
        th = np.arctan2(self.y - y, self.x - x)
        R = self.bullet / 2 * rng.uniform(0.85, 1.05)
        edge = R * (1 + sum(rng.uniform(0, 0.1) * np.cos(k * th + rng.uniform(0, 6.28)) for k in (2, 3, 5)))
        black = np.hypot(x, y) < self.black
        old = np.zeros_like(d, bool)
        for hx, hy in self.holes:
            old |= np.hypot(self.x - hx, self.y - hy) < self.bullet / 2
        torn = (d < edge + 0.7) & (d >= edge) & ~old                    # the bullet's gray wipe, or white fibers
        self.tex[torn] = 42 + self.contrast * 1.2 if black else 120
        self.tex[d < edge] = 42 + self.contrast * rng.uniform(0.6, 1.1) if black else rng.uniform(35, 75)
        self.holes.append((x, y))

    def gray(self):
        """The next still, as the camera's float picture."""
        rng, self.k = self.rng, self.k + 1
        H = np.linalg.inv(self.cam).astype(np.float32)
        X, Y = np.meshgrid(np.arange(self.w, dtype=np.float32), np.arange(self.h, dtype=np.float32))
        q = H[2, 0] * X + H[2, 1] * Y + H[2, 2]
        x, y = (H[0, 0] * X + H[0, 1] * Y + H[0, 2]) / q, (H[1, 0] * X + H[1, 1] * Y + H[1, 2]) / q
        s = rng.normal(0, 1, 6) * (self.wind if self.k > 1 else 0)      # the first still is the one lined up by hand
        x, y = x + 1.5 * s[0] + 0.004 * s[1] * x + 0.003 * s[2] * y, y + 1.5 * s[3] + 0.003 * s[4] * x + 0.004 * s[5] * y
        out = sample(self.tex, (x + self.half) * TEX - 0.5, (self.half - y) * TEX - 0.5)
        out[(np.abs(x) > self.half) | (np.abs(y) > self.half)] = 95
        out *= 1 + self.light * np.sin(self.k / 9) + 0.15 * (X / self.w - 0.5)
        if self.shadow:                                                 # a post's shadow creeping across
            e = x + 0.4 * y - (-self.half + self.k * 1.2)
            out *= 1 - 0.45 * np.clip(0.5 - np.abs(e) / 25 + 0.5, 0, 1)
        return np.clip(out + rng.normal(0, self.noise, out.shape), 0, 255).astype(np.float32)

    def jpeg(self, quality=88):
        from PIL import Image
        b = io.BytesIO()
        Image.fromarray(self.gray().astype(np.uint8)).save(b, "JPEG", quality=quality)
        return b.getvalue()
