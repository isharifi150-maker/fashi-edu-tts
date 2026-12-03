import sys,json,zipfile,re,collections,hashlib,uuid
from urllib.parse import urlencode
from drive_store import DriveStore
from organize_drive import folder
g=int(sys.argv[2])
with zipfile.ZipFile(sys.argv[1]) as z:
    slides=json.loads(z.read(f"grade_{g}_lane.json"))
    catalog=json.loads(z.read("clip_catalog.json"))
d=DriveStore()
files=collections.defaultdict(list)
token=None; seen=set()
while True:
    p={"q":f"trashed = false and name contains 'fasih-v1-g{g}-'","fields":"nextPageToken,incompleteSearch,files(id,name,sha256Checksum,size)","pageSize":1000}
    if token:p["pageToken"]=token
    x=json.loads(d.call(d.base+"?"+urlencode(p)))
    if x.get("incompleteSearch"):raise RuntimeError("Incomplete listing")
    for f in x["files"]:files[f["name"]].append(f)
    token=x.get("nextPageToken")
    if not token:break
    if token in seen:raise RuntimeError("Repeated page")
    seen.add(token)
keys=sorted({s["clip"] for slide in slides for s in slide["segments"]})
assets={}; counts=collections.Counter()
for k in keys:
    spec=catalog[k]
    expected={"fasih":"348f715a4fe52fd4dd39240f420ace2ea29150a3","kokoro":"f3ff3571791e39611d31c381e3a41a3af07b4987","renderer":"split-ar-v2" if spec["language"]=="ar" and len(spec["text"])>150 else "pilot-v1"}
    base=f"fasih-v1-g{g}-{k}"
    aud=[]; meta=[]
    for v in ("","-split-ar-v2"):
        for f in files[base+v+".mp3"]:
            h=f.get("sha256Checksum")
            if not h:h=hashlib.sha256(d.call(d.base+"/"+f["id"]+"?alt=media")).hexdigest()
            if int(f.get("size",0))>0:aud.append((h,f))
        for f in files[base+v+".json"]:
            try:m=json.loads(d.call(d.base+"/"+f["id"]+"?alt=media"))
            except ValueError:continue
            if isinstance(m,dict) and m.get("profile")==expected:meta.append((m,f))
    valid=[(h,a,mf) for h,a in aud for m,mf in meta if m.get("sha256")==h]
    hashes={v[0] for v in valid}
    if len(hashes)!=1:
        counts["unresolved"]+=1;assets[k]={"status":"unresolved"};continue
    h,a,m=sorted(valid,key=lambda v:(v[1]["name"][:-4]!=v[2]["name"][:-5],v[1]["id"],v[2]["id"]))[0]
    assets[k]={"status":"checksum_verified","audio_id":a["id"],"metadata_id":m["id"],"sha256":h,"language":spec["language"],"text":spec["text"],"voice":spec.get("voice"),"speed":spec.get("speed")}
    counts["verified"]+=1
    if len(aud)>1 or len(meta)>1:counts["resolved_conflict"]+=1
    if counts["verified"]%200==0:print("INDEX_PROGRESS",g,counts["verified"],flush=True)
out={}; lessons=collections.defaultdict(list)
for s in slides:
    m=re.fullmatch(r"g(0?[1-5])-u(\d+|welcome)-l(\d+)-s(\d+)",s["id"].lower().replace("_","-"))
    if not m or int(m[1])!=g:raise RuntimeError("Invalid slide ID")
    u="welcome" if m[2]=="welcome" or int(m[2])==0 else str(int(m[2]))
    l=f"g{g}/u{u}/l{int(m[3])}";n=int(m[4]);sid=f"{l}/s{n:03}"
    if sid in out or n<1:raise RuntimeError("Duplicate or invalid slide")
    out[sid]={"source_id":s["id"],"segments":s["segments"]}
    lessons[l].append(n)
gaps={l:sorted(set(range(1,max(ns)+1))-set(ns)) for l,ns in lessons.items()}
payload=json.dumps({"schema":1,"grade":g,"release_status":"pending_original_presentation_validation","slides":out,"assets":assets,"unlisted_positions":gaps,"summary":dict(counts)},ensure_ascii=False,sort_keys=True).encode()
digest=hashlib.sha256(payload).hexdigest()
name=f"fasih-slide-index-g{g}-{digest[:16]}.json"
parent=folder("Slide-Indexes",folder("Fasih-TTS-Generated-Audio"))
fid=d.find(name,live=True)
if not fid:
    boundary=uuid.uuid4().hex
    sep=("--"+boundary+"\r\n").encode()
    body=sep+b"Content-Type: application/json\r\n\r\n"+json.dumps({"name":name,"parents":[parent],"mimeType":"application/json"}).encode()+b"\r\n"+sep+b"Content-Type: application/json\r\n\r\n"+payload+b"\r\n"+("--"+boundary+"--\r\n").encode()
    fid=json.loads(d.call("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",body,"POST","multipart/related; boundary="+boundary))["id"]
if d.call(d.base+"/"+fid+"?alt=media")!=payload:raise RuntimeError("Index upload verification failed")
print("INDEX_SAVED",g,name,"slides",len(out),"assets",len(assets),json.dumps(dict(counts)),flush=True)
if counts["unresolved"]:sys.exit(2)
