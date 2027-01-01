"""The detector on simulated strings: python test_detect.py [strings per condition]"""
import os, sys, time
import numpy as np
from PIL import Image
import io
from detect import Detector, Plane
from simulate import Scene
from faces import FACES

def run(face_key, seed, shots=10, pair=False, **kw):
    """(shots fired, found, false, errors in mm, seconds a look)"""
    face = FACES[face_key]
    sc = Scene(face, seed=seed, **kw)
    rng = np.random.default_rng(1000 + seed)
    see = lambda: np.asarray(Image.open(io.BytesIO(sc.jpeg())).convert("L"), np.float32)
    for _ in range(3):                                              # holes from an earlier string
        sc.shoot(*rng.normal(0, sc.black * 0.6, 2))
    old = len(sc.holes)
    tap = [(x + rng.normal(0, 1.5), y + rng.normal(0, 1.5)) for x, y in sc.points]      # a finger isn't exact
    det = Detector(Plane(tap, sc.black, sc.half / 1.12), sc.bullet)
    det.start([see() for _ in range(5)])
    got, secs, n = [], 0, 0
    def watch(k):
        nonlocal secs, n
        for _ in range(k):
            g = see(); t = time.time()
            got.extend(det.look(g)["holes"]); secs += time.time() - t; n += 1
    watch(4)
    while len(sc.holes) < old + shots:
        for _ in range(2 if pair else 1):
            if len(sc.holes) > old and rng.random() < 0.25:        # some touch the last one
                a = rng.uniform(0, 6.28); d = sc.bullet * rng.uniform(0.6, 1.0)
                x, y = sc.holes[-1][0] + d * np.cos(a), sc.holes[-1][1] + d * np.sin(a)
            else:
                x, y = rng.normal(0, sc.black * 0.55, 2)
            sc.shoot(x, y)
        watch(6)
    watch(6)
    left, errs = list(got), []
    for h in sc.holes[old:]:
        if left:
            d = [np.hypot(g[0] - h[0], g[1] - h[1]) for g in left]
            i = int(np.argmin(d))
            if d[i] < sc.bullet * 0.6:
                errs.append(d[i]); left.pop(i)
    return len(sc.holes) - old, len(errs), len(left), errs, secs / n

CASES = [
    ("calm", "NRA_MR31", dict(wind=0.3, light=0.05)),
    ("wind and changing light", "NRA_MR31", dict(wind=1.5, light=0.25)),
    ("full-size SR-1, wind", "NRA_SR1", dict(wind=1.0)),
    ("moving shadow", "NRA_MR31", dict(wind=1.0, shadow=True)),
    ("noisy camera", "NRA_MR31", dict(wind=1.0, noise=10)),
    ("two shots between looks", "NRA_MR31", dict(wind=1.0, pair=True)),
    ("steep camera (40 degrees)", "NRA_MR31", dict(wind=1.0, angle=40)),
    ("faint holes in the black", "NRA_MR31", dict(wind=1.0, black_contrast=22)),
]
if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    reps, bad = int(sys.argv[1]) if len(sys.argv) > 1 else 2, 0
    pool = ProcessPoolExecutor()
    jobs = [[pool.submit(run, face, s, **kw) for s in range(1, reps + 1)] for _, face, kw in CASES]
    for (name, face, kw), js in zip(CASES, jobs):
        r = [j.result() for j in js]
        shots, hit, false = (sum(x[i] for x in r) for i in range(3))
        errs = [e for x in r for e in x[3]] or [0]
        ok = hit >= 0.9 * shots and false <= 0.05 * shots
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {name}: {hit}/{shots} found, {false} false, error {np.mean(errs):.2f} mm "
              f"(worst {max(errs):.2f}), {np.mean([x[4] for x in r]):.2f} s a look", flush=True)
    sys.exit(bool(bad))
