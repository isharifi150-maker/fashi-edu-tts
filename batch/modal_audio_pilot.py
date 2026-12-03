import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile
import modal

ROOT = Path(__file__).resolve().parent
FASIH = "348f715a4fe52fd4dd39240f420ace2ea29150a3"
KOKORO = "f3ff3571791e39611d31c381e3a41a3af07b4987"
app = modal.App("fasih-audio-pilot")
image = (modal.Image.debian_slim(python_version="3.11")
    .apt_install("espeak-ng", "libsndfile1")
    .pip_install("torch==2.5.1", "torchaudio==2.5.1", index_url="https://download.pytorch.org/whl/cu121")
    .pip_install("numpy==1.26.4", "TTS==0.22.0", "transformers==4.40.2", "huggingface_hub<1", "soundfile", "imageio-ffmpeg==0.6.0", "kokoro==0.9.4")
    .env({"MPLBACKEND":"Agg", "PYTHONUNBUFFERED":"1"})
    .add_local_file(str(ROOT/"modal_gpu_renderer.py"), "/opt/fasih/renderer.py"))

@app.function(image=image, gpu="T4", cpu=2.0, memory=8192,
              timeout=3600, startup_timeout=120, max_containers=1,
              min_containers=0, scaledown_window=2, retries=0)
def render(payload: bytes, grades: list[int]):
    started=time.monotonic()
    result={}
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        bundle=p/"bundle.zip"
        bundle.write_bytes(payload)
        for grade in grades:
            out=p/str(grade)
            subprocess.run([sys.executable,"/opt/fasih/renderer.py",str(bundle),str(out),"--grade",str(grade),"--limit",str(500),"--fasih-revision",FASIH,"--kokoro-revision",KOKORO],check=True,timeout=3400)
            result[grade]={f.name:f.read_bytes() for f in out.iterdir() if f.suffix in (".mp3",".json")}
    print("GPU_RENDER_SECONDS",round(time.monotonic()-started,2),flush=True)
    return result

def plan(bundle, store, grades=(3,4), limit=5):
    if not 2<=limit<=500 or any(g not in (1,2,3,4,5) for g in grades): raise ValueError("Invalid bounded plan")
    catalog=json.loads(bundle.read("clip_catalog.json"))
    reduced={}
    selected={}
    for grade in grades:
        slides=json.loads(bundle.read(f"grade_{grade}_lane.json"))
        keys=list(dict.fromkeys(seg["clip"] for slide in slides for seg in slide["segments"]))
        missing=[]
        existing=0
        for key in keys:
            if len(key)!=64 or any(c not in "0123456789abcdef" for c in key): raise ValueError("Invalid clip key")
            base=f"fasih-v1-g{grade}-{key}"
            try:
                # Presence alone protects old files; no old audio downloads.
                present=any(store.find(prefix+ext) for prefix in (base,base+"-split-ar-v2") for ext in (".mp3",".json"))
            except RuntimeError as e:
                if str(e)!="Ambiguous checkpoint": raise
                present=True
            if present: existing+=1
            else: missing.append(key)
        chosen=[]
        for language in ("ar","en"):
            first=next((key for key in missing if catalog[key]["language"]==language),None)
            if first: chosen.append(first)
        chosen.extend(key for key in missing if key not in chosen and len(chosen)<limit)
        selected[grade]=chosen
        reduced[grade]=[{"segments":[{"clip":key}]} for key in chosen]
        print("INDEX_PLAN",grade,"total",len(keys),"protected_present",existing,"missing",len(missing),"selected",len(chosen),flush=True)
    result=io.BytesIO()
    with zipfile.ZipFile(result,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("clip_catalog.json",json.dumps({k:catalog[k] for keys in selected.values() for k in keys}))
        for grade,slides in reduced.items(): z.writestr(f"grade_{grade}_lane.json",json.dumps(slides))
    return result.getvalue(),selected

@app.local_entrypoint()
def main():
    from drive_store import DriveStore
    store=DriveStore()
    payload=Path(os.environ["FASIH_PLAN_PATH"]).read_bytes()
    selected={int(k):v for k,v in json.loads(Path(os.environ["FASIH_SELECTION_PATH"]).read_text()).items()}
    grades=[g for g,keys in selected.items() if keys]
    if not grades: return
    # No Drive credentials are supplied to the remote function.
    files=render.remote(payload,grades)
    with tempfile.TemporaryDirectory() as tmp:
        for grade in grades:
            out=Path(tmp)/str(grade);out.mkdir()
            expected={k+ext for k in selected[grade] for ext in (".mp3",".json")}
            if set(files[grade])!=expected: raise RuntimeError("Unexpected output set")
            for name,data in files[grade].items(): (out/name).write_bytes(data)
            for key in selected[grade]:
                meta=json.loads((out/(key+".json")).read_text())
                data=(out/(key+".mp3")).read_bytes()
                assert data and hashlib.sha256(data).hexdigest()==meta["sha256"]
                assert meta["profile"]["fasih"]==FASIH and meta["profile"]["kokoro"]==KOKORO
                store.save_clip(grade,key,out)
                print("DRIVE_VERIFIED_NEW",grade,key,flush=True)
    print("PILOT_FINISHED",sum(map(len,selected.values())),flush=True)


def prepare():
    from drive_store import DriveStore
    store=DriveStore()
    start=time.monotonic()
    with zipfile.ZipFile(os.environ["FASIH_BUNDLE_PATH"]) as bundle:
        payload,selected=plan(bundle,store,grades=(int(os.environ.get("FASIH_GRADE","3")),),limit=int(os.environ.get("FASIH_BATCH_LIMIT","80")))
    Path(os.environ["FASIH_PLAN_PATH"]).write_bytes(payload)
    Path(os.environ["FASIH_SELECTION_PATH"]).write_text(json.dumps(selected))
    print("INDEX_SECONDS",round(time.monotonic()-start,2),flush=True)
    print("REAL_DRIVE_INDEX_OK",sum(map(len,selected.values())),flush=True)
