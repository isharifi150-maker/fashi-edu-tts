"""Merge verified audio for G5 U4 L4-L6 into the latest private slide index."""
import hashlib, json, re, sys, zipfile
from urllib.parse import urlencode
from drive_store import DriveStore

FASIH = "348f715a4fe52fd4dd39240f420ace2ea29150a3"
KOKORO = "f3ff3571791e39611d31c381e3a41a3af07b4987"
PREFIX = re.compile(r"^fasih-slide-index-g5-[0-9a-f]{16}\.json$")

def latest_index(store):
    params = {"q": "trashed = false and name contains 'fasih-slide-index-g5-'", "fields": "nextPageToken,incompleteSearch,files(id,name,modifiedTime)", "pageSize": 1000}
    found, token, seen = [], None, set()
    while True:
        q = dict(params)
        if token:
            q["pageToken"] = token
        data = json.loads(store.call(store.base + "?" + urlencode(q)))
        if data.get("incompleteSearch"):
            raise RuntimeError("Drive index listing incomplete")
        found.extend(f for f in data.get("files", []) if PREFIX.fullmatch(f["name"]))
        token = data.get("nextPageToken")
        if not token:
            break
        if token in seen:
            raise RuntimeError("Repeated Drive page token")
        seen.add(token)
    if not found:
        raise RuntimeError("No existing grade-five slide index found")
    found.sort(key=lambda f: (f.get("modifiedTime", ""), f["id"]), reverse=True)
    fid = found[0]["id"]
    index = json.loads(store.call(store.base + "/" + fid + "?alt=media"))
    if index.get("grade") != 5 or not isinstance(index.get("slides"), dict) or not isinstance(index.get("assets"), dict):
        raise RuntimeError("Latest index has invalid schema")
    return fid, index

def verify_asset(store, key, spec):
    base = f"fasih-v1-g5-{key}"
    candidates = []
    for suffix in ("", "-split-ar-v2"):
        mp3_name, json_name = base + suffix + ".mp3", base + suffix + ".json"
        mp3_id, json_id = store.find(mp3_name), store.find(json_name)
        if bool(mp3_id) != bool(json_id):
            raise RuntimeError(f"Incomplete Drive clip pair: {key}")
        if not mp3_id:
            continue
        raw = store.call(store.base + "/" + json_id + "?alt=media")
        audio = store.call(store.base + "/" + mp3_id + "?alt=media")
        meta = json.loads(raw)
        profile = meta.get("profile")
        wanted_renderer = "split-ar-v2" if spec["language"] == "ar" and len(spec["text"]) > 150 else "pilot-v1"
        if profile != {"fasih": FASIH, "kokoro": KOKORO, "renderer": wanted_renderer}:
            continue
        digest = hashlib.sha256(audio).hexdigest()
        if not audio or digest != meta.get("sha256"):
            raise RuntimeError(f"Audio checksum mismatch: {key}")
        candidates.append({"status": "checksum_verified", "audio_id": mp3_id, "metadata_id": json_id,
                           "sha256": digest, "language": spec["language"], "text": spec["text"],
                           "voice": spec["voice"], "speed": spec["speed"]})
    unique = {item["sha256"]: item for item in candidates}
    if len(unique) != 1:
        raise RuntimeError(f"Could not uniquely verify Drive audio: {key}")
    return next(iter(unique.values()))

def main():
    bundle = sys.argv[1]
    with zipfile.ZipFile(bundle) as z:
        catalog = json.loads(z.read("clip_catalog.json"))
        target = json.loads(z.read("grade_5_lane.json"))
    store = DriveStore()
    fid, index = latest_index(store)
    additions, specs = {}, {}
    for row in target:
        m = re.fullmatch(r"g5-u04-l(0[456])-s(\d{3})", row["id"])
        if not m:
            raise RuntimeError("Bundle contains out-of-scope slide")
        lesson, number = int(m[1]), int(m[2])
        sid = f"g5/u4/l{lesson}/s{number:03}"
        source_id = row["id"]
        entry = {"source_id": source_id, "segments": row["segments"]}
        if sid in index["slides"]:
            if index["slides"][sid] != entry:
                raise RuntimeError(f"Existing slide index differs: {sid}")
        else:
            additions[sid] = entry
        for segment in row["segments"]:
            key = segment["clip"]
            if key not in catalog:
                raise RuntimeError("Clip missing from catalog")
            specs[key] = catalog[key]
    if len(target) != 133 or len(specs) != 292:
        raise RuntimeError("Bundle counts differ from reviewed scope")
    assets = {key: verify_asset(store, key, spec) for key, spec in specs.items()}
    index["slides"].update(additions)
    index["assets"].update(assets)
    lesson_nums = {}
    for sid in index["slides"]:
        m = re.fullmatch(r"g5/u(\d+)/l(\d+)/s(\d+)", sid)
        if m:
            lesson_nums.setdefault(f"g5/u{int(m[1])}/l{int(m[2])}", []).append(int(m[3]))
    index["unlisted_positions"] = {lesson: sorted(set(range(1, max(nums)+1)) - set(nums)) for lesson, nums in lesson_nums.items()}
    index["summary"] = {"verified": sum(v.get("status") == "checksum_verified" for v in index["assets"].values())}
    payload = json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    name = "fasih-slide-index-g5-" + hashlib.sha256(payload).hexdigest()[:16] + ".json"
    from organize_drive import folder
    parent = folder("Slide-Indexes", folder("Fasih-TTS-Generated-Audio"))
    boundary = "fasih_" + __import__("uuid").uuid4().hex
    sep = ("--" + boundary + "\r\n").encode()
    body = (sep + b"Content-Type: application/json\r\n\r\n" +
            json.dumps({"name": name, "parents": [parent], "mimeType": "application/json"}).encode() +
            b"\r\n" + sep + b"Content-Type: application/json\r\n\r\n" + payload +
            b"\r\n--" + boundary.encode() + b"--\r\n")
    out_id = store.find(name, live=True)
    if out_id:
        if store.call(store.base + "/" + out_id + "?alt=media") != payload:
            raise RuntimeError("Existing updated index differs; refusing overwrite")
    else:
        result = json.loads(store.call("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",
                                       body, "POST", "multipart/related; boundary=" + boundary))
        out_id = result["id"]
        if store.call(store.base + "/" + out_id + "?alt=media") != payload:
            raise RuntimeError("Updated slide index readback failed")
    print(f"SLIDE_INDEX_MERGED source={fid} new={out_id} slides_added={len(additions)} assets_verified={len(assets)} index={name}", flush=True)

if __name__ == "__main__":
    main()
