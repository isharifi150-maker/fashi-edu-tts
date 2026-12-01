import json, hashlib, re, sys
from pathlib import Path
SPEED={1:.85,2:.85,3:.9,4:.95,5:1.,6:1.}
PAUSE={1:4,2:4,3:3,4:3,5:2.5,6:2.5}
def plan(slides):
    seen=set()
    result=[]
    for slide in slides:
        ident=slide["id"]
        grade=slide["grade"]
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9_-]+",ident) or ident in seen or type(grade) is not int or grade not in SPEED:
            raise ValueError(f"Invalid or duplicate slide: {ident}")
        seen.add(ident)
        segments=[]
        for s in slide["segments"]:
            lang=s["language"]
            text=s["text"].strip()
            if lang not in ("ar","en") or not text or (lang=="ar" and re.search(r"[A-Za-z]",text)) or (lang=="en" and re.search(r"[\u0600-\u06ff]",text)):
                raise ValueError(f"Invalid language segment: {ident}")
            pause=float(s.get("pause",PAUSE[grade] if s.get("repeat") else .5))
            if not 0<=pause<=30: raise ValueError("Invalid pause")
            segments.append(dict(language=lang,text=text,pause=pause,voice="fasih" if lang=="ar" else "am_michael",speed=1 if lang=="ar" else SPEED[grade]))
        if not segments: raise ValueError("Empty slide")
        spec=dict(version="pilot-v1",segments=segments)
        digest=hashlib.sha256(json.dumps(spec,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        result.append(dict(id=ident,grade=grade,audio_key=digest+".mp3",spec=spec))
    return result
if __name__=="__main__":
    source=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    planned=plan(source)
    Path(sys.argv[2]).write_text(json.dumps(planned,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{len(planned)} slides; {len(set(p['audio_key'] for p in planned))} unique audio files")
