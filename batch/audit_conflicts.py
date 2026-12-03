import json,zipfile,sys,hashlib,collections,subprocess,tempfile, pathlib
from drive_store import DriveStore
from generate_clips import indexed_pending
grade=int(sys.argv[2])
with zipfile.ZipFile(sys.argv[1]) as z:
    catalog=json.loads(z.read("clip_catalog.json"))
    keys=list(dict.fromkeys(s["clip"] for slide in json.loads(z.read(f"grade_{grade}_lane.json")) for s in slide["segments"]))
d=DriveStore()
_,protected,conflicts=indexed_pending(d,grade,keys,1)
idx=d._indexes[grade]
counts=collections.Counter()
for k in keys:
    base=f"fasih-v1-g{grade}-{k}"
    names=[base+v+e for v in ("","-split-ar-v2") for e in (".mp3",".json")]
    ids=[idx.get(n,set()) for n in names]
    if (len(ids[0])==len(ids[1])==1 and not any(ids[2:])) or (len(ids[2])==len(ids[3])==1 and not any(ids[:2])): continue
    if not any(ids): counts["missing"]+=1; continue
    audios=[]; metas=[]
    for i,group in enumerate(ids):
        for fid in sorted(group):
            raw=d.call(d.base+"/"+fid+"?alt=media")
            if i%2==0:
                with tempfile.TemporaryDirectory() as tmp:
                    p=pathlib.Path(tmp)/"a.mp3";p.write_bytes(raw)
                    ok=bool(raw) and subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(p),"-f","null","-"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
                audios.append((hashlib.sha256(raw).hexdigest(),ok))
            else:
                try:
                    m=json.loads(raw)
                    if isinstance(m,dict): metas.append(m)
                except (ValueError,TypeError): pass
    expected={"fasih":"348f715a4fe52fd4dd39240f420ace2ea29150a3","kokoro":"f3ff3571791e39611d31c381e3a41a3af07b4987","renderer":"split-ar-v2" if catalog[k]["language"]=="ar" and len(catalog[k]["text"])>150 else "pilot-v1"}
    valid={h for h,ok in audios if ok and any(m.get("sha256")==h and m.get("profile")==expected for m in metas)}
    status="verified_unique" if len(valid)==1 else "multiple_valid_audio" if len(valid)>1 else "no_valid_pair"
    counts[status]+=1
    print("AUDIT_CASE",grade,k,status,"audio",len(audios),"metadata",len(metas),flush=True)
print("AUDIT_SUMMARY",grade,"protected",protected,"conflicts",conflicts,json.dumps(counts),flush=True)
