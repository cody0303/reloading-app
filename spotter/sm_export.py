"""Writes strings in ShotMarker's export format (a .tar of string-<id>.z files and archive.txt), so the reloading app's
Upload Sessions takes them like a range's ShotMarker export, with no changes to the app. Shots go in unencoded:
x and y in mm from the center, y up, a unique millisecond timestamp each (the app uses it to tell saved shots apart)."""
import datetime, io, json, tarfile, zlib


def labels(shots):
    """ShotMarker's score string: sighters S1, S2, ..., the others 1, 2, ..."""
    out, s, n = [], 0, 0
    for sh in shots:
        if sh["sighter"]:
            s += 1
            out.append(f"S{s}:{sh['score']}")
        else:
            n += 1
            out.append(f"{n}:{sh['score']}")
    return ",".join(out) + ","


def string_id(doc):
    return str(doc["ts_ms"])


def build_tar(docs):
    """Bytes of a .tar holding the saved strings in `docs`."""
    archive, files = {}, []
    for d in docs:
        sid, ts = string_id(d), d["ts_ms"]
        shots = [{"x": s["x_mm"], "y": s["y_mm"], "sighter": s["sighter"], "ts": s["ts"]} for s in d["shots"]]
        body = {"id": 1, "width": 1200, "height": 1200, "dist": d["distance"], "dist_unit": d["dist_unit"],
                "face_id": d["face_id"], "cal_x": 0, "cal_y": 0, "shots": shots, "encoded": False,
                "score_string": labels(d["shots"]), "bullet": d["bullet_mm"], "ts": ts, "name": d["name"], "label": "Spotter"}
        files.append((f"string-{sid}.z", zlib.compress(json.dumps(body).encode("utf-8"))))
        when = datetime.datetime.fromtimestamp(ts / 1000)
        archive[sid] = {"name": d["name"], "ts": ts, "count": len(shots), "group_text": f"{d['total']}-{d['xs']}X",
                        "has_flag": False, "face_id": d["face_id"], "target_name": "Spotter",
                        "distance": f"{d['distance']:g}{d['dist_unit']}", "time": when.strftime("%I:%M %p").lstrip("0").lower()}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, data in files + [("archive.txt", json.dumps(archive).encode("utf-8"))]:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            ti.mtime = archive and max(a["ts"] for a in archive.values()) // 1000
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()
