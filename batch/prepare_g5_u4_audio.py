"""Compile only approved Grade 5 Unit 4 Lessons 4-6 narration references."""
import argparse, hashlib, json, re, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HEAD = re.compile(r"^Unit 4[^\n]* · Lesson ([456])[^\n]*$", re.M)
SLIDE = re.compile(r"^الشريحة (\d+) ·[^\n]*$", re.M)
FIELDS = re.compile(r"^الشرح الصوتي لإبراهيم\s*\n(.*?)^مقاطع النطق الإنجليزية\s*\n(.*?)^نوع النشاط التفاعلي\s*$", re.M | re.S)
EXPECTED = {4: 46, 5: 45, 6: 42}

def paragraphs(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    return "\n".join("".join(t.text or "" for t in p.iter(W + "t")) for p in root.iter(W + "p"))

def compile_target(text):
    headings = list(HEAD.finditer(text))
    if len(headings) != 3:
        raise ValueError(f"Expected exactly 3 Unit 4 lesson headings, found {len(headings)}")
    if [int(h.group(1)) for h in headings] != [4, 5, 6]:
        raise ValueError("Target lesson sequence mismatch")
    catalog, slides = {}, []
    refs = 0
    for i, h in enumerate(headings):
        lesson = int(h.group(1))
        body = text[h.end():headings[i+1].start() if i+1 < len(headings) else len(text)]
        marks = list(SLIDE.finditer(body))
        if [int(m.group(1)) for m in marks] != list(range(1, EXPECTED[lesson] + 1)):
            raise ValueError(f"Slide order/count mismatch for lesson {lesson}")
        narrated = 0
        for j, m in enumerate(marks):
            block = body[m.end():marks[j+1].start() if j+1 < len(marks) else len(body)]
            fields = FIELDS.search(block)
            if not fields:
                raise ValueError(f"Narration fields missing: lesson={lesson}, slide={j+1}")
            ar, en = fields.groups()
            segments = []
            pieces = [("ar", ar.strip())] + [("en", line.strip()) for line in en.splitlines()]
            for lang, value in pieces:
                if not value or value in ("—", "–", "-"):
                    continue
                if (lang == "ar" and re.search(r"[A-Za-z]", value)) or (lang == "en" and re.search(r"[\u0600-\u06ff]", value)):
                    raise ValueError(f"Mixed-language narration: lesson={lesson}, slide={j+1}")
                spec = {"language": lang, "text": value, "voice": "fasih" if lang == "ar" else "am_michael", "speed": 1.0}
                key = hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                catalog[key] = spec
                segments.append({"clip": key, "pause": 0.5 if lang == "ar" else 2.5})
                refs += 1
            if segments:
                narrated += 1
            slides.append({"id": f"g5-u04-l{lesson:02}-s{j+1:03}", "grade": 5, "segments": segments})
        print(f"TARGET_LESSON {lesson} slides={len(marks)} narrated={narrated}", flush=True)
    print(f"TARGET_TOTAL slides={len(slides)} references={refs} unique={len(catalog)}", flush=True)
    if (len(slides), refs, len(catalog)) != (133, 340, 292):
        raise ValueError("Target narration totals differ from reviewed request; stop for review")
    return catalog, slides

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("bundle", type=Path)
    a = ap.parse_args()
    catalog, slides = compile_target(paragraphs(a.source))
    with zipfile.ZipFile(a.bundle, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("clip_catalog.json", json.dumps(catalog, ensure_ascii=False))
        z.writestr("grade_5_lane.json", json.dumps(slides, ensure_ascii=False))
if __name__ == "__main__":
    main()
