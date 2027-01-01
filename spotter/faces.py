"""Target faces and scoring, from the reloading app's faces.js (the one copy: beside this file when installed on a
phone, in static/ in the repository)."""
import json, os

_here = os.path.dirname(os.path.abspath(__file__))
_path = next(p for p in (os.path.join(_here, "faces.js"), os.path.join(_here, "..", "static", "faces.js")) if os.path.exists(p))
with open(_path, encoding="utf-8") as _f:
    _t = _f.read()
# Round faces with a black to line up on
FACES = {k: f for k, f in json.loads(_t[_t.index("{", _t.index("SM_FACES")):_t.rindex("}") + 1]).items()
         if not f.get("polys") and any(r["dark"] for r in f["rings"])}


def black_r(face):
    return max(r["r"] for r in face["rings"] if r["dark"])


def score(x, y, bullet_mm, face):
    """'X' or the ring's value, as ring_score in app.py: the first ring, working outward, that the bullet reaches."""
    half, board = bullet_mm / 2, face.get("board") or {}
    w, h = board.get("w"), board.get("h")
    if w and h and (abs(x) > w / 2 + half or abs(y) > h / 2 + half):
        return "0"
    d = (x * x + y * y) ** 0.5
    for r in sorted(face["rings"], key=lambda r: r["r"]):
        if d < r["r"] + half:
            return str(r["score"])
    return str(board.get("score") or 0)
