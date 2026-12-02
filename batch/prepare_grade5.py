"""Compile reviewed grade-five lessons from private Word source, never publish text."""
import argparse, hashlib, json, re, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
COUNTS=[[37,45,45],[46,45,45,45,42,39],[46,45,45,46,41,38],[46,45,45,46,45,33],[46,42,46]]
def paragraphs(path):
    with zipfile.ZipFile(path) as z:
        root=ET.fromstring(z.read("word/document.xml"))
    return "\n".join("".join(t.text or "" for t in p.iter(W+"t")) for p in root.iter(W+"p"))
def compile_grade5(text):
    headings=list(re.finditer(r"^(?:Welcome Unit|Unit [1-4][^\n]*?) · Lesson (\d+)[^\n]*$",text,re.M))
    expected=[(u,l,n) for u,counts in enumerate(COUNTS) for l,n in enumerate(counts,1)]
    if len(headings)<len(expected): raise ValueError("Missing reviewed lessons")
    catalog={}; slides=[]; excluded=0
    for i,(unit,lesson,count) in enumerate(expected):
        h=headings[i]
        actual_unit=0 if h.group(0).startswith("Welcome") else int(h.group(0)[5])
        if (actual_unit,int(h.group(1)))!=(unit,lesson): raise ValueError("Lesson sequence changed")
        body=text[h.end():headings[i+1].start() if i+1<len(headings) else len(text)]
        marks=list(re.finditer(r"^الشريحة (\d+) ·[^\n]*$",body,re.M))
        numbers=[int(m.group(1)) for m in marks]
        # Three reviewed lessons contain a documented continuation counter reset.
        # Only accept the exact audited patterns and retain the true lesson-local order.
        reset={(1,4):12,(1,5):14,(2,1):13}.get((unit,lesson))
        normal=list(range(1,count+1))
        allowed=list(range(1,reset+1))+list(range(1,count-reset+1)) if reset else normal
        if numbers!=normal and numbers!=allowed:
            raise ValueError(f"Reviewed slide sequence mismatch: unit={unit}, lesson={lesson}, expected={count}, found={len(numbers)}, numbers={numbers}")
        if numbers!=normal:
            print("GRADE5_SEQUENCE_CORRECTED",unit,lesson,reset,count,flush=True)
        for j,m in enumerate(marks):
            block=body[m.end():marks[j+1].start() if j+1<len(marks) else len(body)]
            fields=re.search(r"^الشرح الصوتي لإبراهيم\s*\n(.*?)^مقاطع النطق الإنجليزية\s*\n(.*?)^نوع النشاط التفاعلي\s*$",block,re.M|re.S)
            if not fields: raise ValueError("Missing narration field")
            ar,en=fields.groups()
            segments=[]
            for lang,values in (("ar",[ar.strip()]),("en",en.strip().splitlines())):
                for raw in values:
                    t=raw.strip()
                    if not t or t in ("—","–","-"): continue
                    if (lang=="ar" and re.search(r"[A-Za-z]",t)) or (lang=="en" and re.search(r"[\u0600-\u06ff]",t)): raise ValueError("Mixed language in narration")
                    spec={"language":lang,"text":t,"voice":"fasih" if lang=="ar" else "am_michael","speed":1.0}
                    key=hashlib.sha256(json.dumps(spec,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                    catalog[key]=spec
                    segments.append({"clip":key,"pause":2.5 if lang=="en" else .5})
            if not segments: excluded+=1
            slides.append({"id":f"g5-u{unit:02}-l{lesson:02}-s{j+1:03}","grade":5,"segments":segments})
    assert len(slides)==sum(map(sum,COUNTS))
    print("GRADE5_REVIEWED",len(slides),"no_audio",excluded,"unique_clips",len(catalog),flush=True)
    return catalog,slides
def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path);p.add_argument("bundle",type=Path)
    a=p.parse_args()
    catalog,slides=compile_grade5(paragraphs(a.source))
    with zipfile.ZipFile(a.bundle,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("clip_catalog.json",json.dumps(catalog,ensure_ascii=False))
        z.writestr("grade_5_lane.json",json.dumps(slides,ensure_ascii=False))
if __name__=="__main__": main()
