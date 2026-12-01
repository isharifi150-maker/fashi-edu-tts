"""Local bounded renderer. No uploads or paid APIs. Pilot settings only."""
import argparse, hashlib, json, os, subprocess, tempfile
from pathlib import Path
from validate_manifest import plan
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def atomic_json(p,obj):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    os.replace(tmp,p)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("manifest",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--limit",type=int,default=3,choices=range(1,11))
    args=ap.parse_args()
    slides=plan(json.loads(args.manifest.read_text(encoding="utf-8")))
    args.output.mkdir(parents=True,exist_ok=True)
    state_path=args.output/"state.json"
    state=json.loads(state_path.read_text()) if state_path.exists() else {}
    pending=[]
    seen=set()
    for slide in slides:
        key=slide["audio_key"]
        if key in seen: continue
        seen.add(key)
        p=args.output/key
        if p.is_file() and state.get(key,{}).get("sha256")==digest(p): continue
        pending.append(slide)
    if pending:
        import torch, numpy as np, soundfile as sf, imageio_ffmpeg
        from huggingface_hub import snapshot_download
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts
        from kokoro import KPipeline
        path=snapshot_download("NightPrince/Fasih-TTS-V1",allow_patterns=["config.json","model.pth","vocab.json","speaker_latents.pt","speakers_xtts.pth"])
        config=XttsConfig()
        config.load_json(path+"/config.json")
        model=Xtts.init_from_config(config)
        model.load_checkpoint(config,checkpoint_dir=path,checkpoint_path=path+"/model.pth",vocab_path=path+"/vocab.json",use_deepspeed=False)
        model.cpu().eval()
        lat=torch.load(path+"/speaker_latents.pt",map_location="cpu",weights_only=True)
        english=KPipeline(lang_code="a",device="cpu",repo_id="hexgrad/Kokoro-82M")
        for slide in pending[:args.limit]:
            parts=[]
            cache={}
            for s in slide["spec"]["segments"]:
                k=(s["language"],s["text"],s["speed"])
                if k not in cache:
                    torch.manual_seed(42)
                    with torch.inference_mode():
                        if s["language"]=="ar":
                            a=np.asarray(model.inference(s["text"],"ar",lat["gpt_cond_latent"],lat["speaker_embedding"],temperature=.65,repetition_penalty=2.)["wav"],dtype=np.float32)
                        else:
                            a=np.concatenate([np.asarray(x,dtype=np.float32) for _,_,x in english(s["text"],voice="am_michael",speed=s["speed"])])
                    if not a.size or not np.isfinite(a).all(): raise ValueError("Invalid audio")
                    cache[k]=a
                parts.extend([cache[k],np.zeros(round(24000*s["pause"]),dtype=np.float32)])
            audio=np.concatenate(parts)
            key=slide["audio_key"]
            target=args.output/key
            with tempfile.TemporaryDirectory(dir=args.output) as d:
                wav=Path(d)/"audio.wav"
                mp3=Path(d)/"audio.mp3"
                sf.write(wav,audio,24000)
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-y","-i",str(wav),"-codec:a","libmp3lame","-b:a","64k",str(mp3)],check=True)
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-i",str(mp3),"-f","null","-"],check=True)
                os.replace(mp3,target)
            state[key]={"sha256":digest(target),"seconds":len(audio)/24000,"bytes":target.stat().st_size}
            atomic_json(state_path,state)
    ready={s["id"]:s["audio_key"] for s in slides if (args.output/s["audio_key"]).is_file() and state.get(s["audio_key"],{}).get("sha256")==digest(args.output/s["audio_key"])}
    atomic_json(args.output/"audio-index.json",ready)
    print(f"Ready: {len(ready)}/{len(slides)} slides")
if __name__=="__main__": main()
