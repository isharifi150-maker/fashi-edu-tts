"""Render private four-lane ZIP locally; no uploads or paid APIs."""
import argparse, hashlib, json, os, re, tempfile, subprocess, zipfile
from pathlib import Path

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def split_ar(text, limit=150):
    parts=[]
    current=""
    for word in text.split():
        if len(word)>limit: raise ValueError("Oversized Arabic word")
        if current and len(current)+1+len(word)>limit:
            parts.append(current); current=""
        current=(current+" "+word).strip()
        if current.endswith(("،","؛",".","؟","!")):
            parts.append(current); current=""
    if current: parts.append(current)
    if " ".join(parts)!=" ".join(text.split()): raise ValueError("Text mismatch")
    return parts

def indexed_pending(store, grade, keys, limit):
    pending=[]; protected=0; conflicts=0
    for key in keys:
        base=f"fasih-v1-g{grade}-{key}"
        try:
            found=[store.find(prefix+ext) for prefix in (base,base+"-split-ar-v2") for ext in (".mp3",".json")]
        except RuntimeError as e:
            if str(e)!="Ambiguous checkpoint": raise
            protected+=1; conflicts+=1; continue
        if any(found):
            protected+=1
            if not ((found[0] and found[1] and not any(found[2:])) or (found[2] and found[3] and not any(found[:2]))):
                conflicts+=1
            continue
        if len(pending)<limit: pending.append(key)
    return pending,protected,conflicts

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("bundle",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--grade",type=int,choices=range(1,5),required=True)
    ap.add_argument("--limit",type=int,default=5)
    ap.add_argument("--plan-only",action="store_true")
    ap.add_argument("--drive",action="store_true")
    ap.add_argument("--indexed",action="store_true")
    ap.add_argument("--fasih-revision")
    ap.add_argument("--kokoro-revision")
    a=ap.parse_args()
    if a.limit<1: ap.error("limit must be positive")
    with zipfile.ZipFile(a.bundle) as z:
        catalog=json.loads(z.read("clip_catalog.json"))
        slides=json.loads(z.read(f"grade_{a.grade}_lane.json"))
    keys=list(dict.fromkeys(s["clip"] for slide in slides for s in slide["segments"]))
    for k in keys:
        if not re.fullmatch(r"[0-9a-f]{64}",k): raise ValueError("Invalid clip ID")
        c=catalog[k]
        if c["language"] not in ("ar","en") or not c["text"].strip(): raise ValueError("Invalid clip")
        if c["language"]=="ar" and (c["voice"]!="fasih" or c["speed"]!=1): raise ValueError("Invalid Arabic settings")
        if c["language"]=="en" and c["speed"]!={1:.85,2:.85,3:.90,4:.95}[a.grade]: raise ValueError("Invalid English speed")
    print(f"Grade {a.grade}: {len(slides)} slides, {len(keys)} clips")
    if a.plan_only: return
    for rev in (a.fasih_revision,a.kokoro_revision):
        if not rev or not re.fullmatch(r"[0-9a-f]{40}",rev): ap.error("Pinned model commit revisions required")
    a.output.mkdir(parents=True,exist_ok=True)
    profile={"fasih":a.fasih_revision,"kokoro":a.kokoro_revision,"renderer":"pilot-v1"}
    def clip_profile(k):
        return dict(profile,renderer="split-ar-v2") if catalog[k]["language"]=="ar" and len(catalog[k]["text"])>150 else profile
    def ready(k):
        p=a.output/(k+".mp3")
        m=a.output/(k+".json")
        try:
            d=json.loads(m.read_text())
            return d["profile"]==clip_profile(k) and d["sha256"]==digest(p)
        except (OSError,ValueError,KeyError): return False
    store=None
    if a.drive:
        from drive_store import DriveStore
        store=DriveStore()
    protected=0
    if a.indexed:
        if not store: ap.error("--indexed requires --drive")
        import time
        started=time.monotonic()
        pending,protected,conflicts=indexed_pending(store,a.grade,keys,a.limit)
        pending=[k for k in pending if not ready(k)]
        print("INDEX_SECONDS",round(time.monotonic()-started,2),flush=True)
        print("INDEX_PLAN",a.grade,"total",len(keys),"protected_present",protected,"conflicts",conflicts,"selected",len(pending),flush=True)
    else:
        pending=[]
        conflicts=0
        restored=0
        for k in keys:
            if ready(k): continue
            if store:
                try:
                    if store.restore_clip(a.grade,k,a.output,clip_profile(k)):
                        restored+=1
                        continue
                except RuntimeError as e:
                    if not str(e).startswith("Existing "): raise
                    conflicts+=1
                    print("CHECKPOINT_CONFLICT",k,flush=True)
                    continue
            if len(pending)<a.limit: pending.append(k)
    print("CHECKPOINT_SUMMARY",a.grade,"total",len(keys),"verified",sum(ready(k) for k in keys),"conflicts",conflicts,"selected",len(pending),flush=True)
    if not pending: return
    import torch, numpy as np, soundfile as sf, imageio_ffmpeg
    from huggingface_hub import snapshot_download
    model=english=lat=None
    if any(catalog[k]["language"]=="ar" for k in pending):
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts
        path=snapshot_download("NightPrince/Fasih-TTS-V1",revision=a.fasih_revision,allow_patterns=["config.json","model.pth","vocab.json","speaker_latents.pt","speakers_xtts.pth"])
        config=XttsConfig()
        config.load_json(path+"/config.json")
        model=Xtts.init_from_config(config)
        model.load_checkpoint(config,checkpoint_dir=path,checkpoint_path=path+"/model.pth",vocab_path=path+"/vocab.json",use_deepspeed=False)
        model.cpu().eval()
        lat=torch.load(path+"/speaker_latents.pt",map_location="cpu",weights_only=True)
    if any(catalog[k]["language"]=="en" for k in pending):
        from kokoro import KPipeline, KModel
        path=Path(snapshot_download("hexgrad/Kokoro-82M",revision=a.kokoro_revision,allow_patterns=["config.json","kokoro-v1_0.pth","voices/am_michael.pt"]))
        km=KModel(repo_id="hexgrad/Kokoro-82M",config=str(path/"config.json"),model=str(path/"kokoro-v1_0.pth")).to("cpu").eval()
        english=KPipeline(lang_code="a",model=km,repo_id="hexgrad/Kokoro-82M",device="cpu")
        voice=torch.load(path/"voices/am_michael.pt",map_location="cpu",weights_only=True)
    for k in pending:
        c=catalog[k]
        torch.manual_seed(42)
        with torch.inference_mode():
            if c["language"]=="ar":
                parts=split_ar(c["text"]) if len(c["text"])>150 else [c["text"]]
                audio=np.concatenate([np.asarray(model.inference(part,"ar",lat["gpt_cond_latent"],lat["speaker_embedding"],temperature=.65,repetition_penalty=2.)["wav"],dtype=np.float32) for part in parts])
            else:
                audio=np.concatenate([np.asarray(x,dtype=np.float32) for _,_,x in english(c["text"],voice=voice,speed=c["speed"])])
        if not audio.size or not np.isfinite(audio).all(): raise ValueError("Invalid audio")
        with tempfile.TemporaryDirectory(dir=a.output) as d:
            wav=Path(d)/"audio.wav"; mp3=Path(d)/"audio.mp3"; meta=Path(d)/"meta.json"
            sf.write(wav,audio,24000)
            ff=imageio_ffmpeg.get_ffmpeg_exe()
            subprocess.run([ff,"-v","error","-y","-i",str(wav),"-codec:a","libmp3lame","-b:a","64k",str(mp3)],check=True)
            subprocess.run([ff,"-v","error","-i",str(mp3),"-f","null","-"],check=True)
            meta.write_text(json.dumps({"profile":clip_profile(k),"sha256":digest(mp3),"seconds":len(audio)/24000}))
            os.replace(mp3,a.output/(k+".mp3"))
            os.replace(meta,a.output/(k+".json"))
        if store: store.save_clip(a.grade,k,a.output)
        print("Completed",k,flush=True)
    print("Ready",sum(ready(k) for k in keys),"/",len(keys),"new",len(pending),"protected_present",protected,"conflicts",conflicts,flush=True)
if __name__=="__main__": main()
