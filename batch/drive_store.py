"""OAuth drive.file storage; never log credentials or curriculum content."""
import os, json, hashlib, urllib.request as u, urllib.parse as p
from pathlib import Path

class DriveStore:
    def __init__(self):
        self.token=None
        self.base="https://www.googleapis.com/drive/v3/files"
    def refresh(self):
        data=p.urlencode(dict(client_id=os.environ["DRIVE_CLIENT_ID"],client_secret=os.environ["DRIVE_CLIENT_SECRET"],refresh_token=os.environ["DRIVE_REFRESH_TOKEN"],grant_type="refresh_token")).encode()
        with u.urlopen(u.Request("https://oauth2.googleapis.com/token",data=data),timeout=60) as r:
            self.token=json.load(r)["access_token"]
    def call(self,url,data=None,method=None,ctype="application/json"):
        if not self.token: self.refresh()
        for attempt in range(2):
            try:
                with u.urlopen(u.Request(url,data=data,method=method,headers={"Authorization":"Bearer "+self.token,"Content-Type":ctype}),timeout=90) as r:
                    return r.read()
            except u.HTTPError as e:
                if e.code==401 and attempt==0: self.refresh(); continue
                raise RuntimeError(f"Drive HTTP {e.code}") from None
    def find(self,name):
        q="trashed = false and name = '"+name+"'"
        result=json.loads(self.call(self.base+"?"+p.urlencode({"q":q,"fields":"files(id,name),nextPageToken","pageSize":100})))
        files=result["files"]
        if len(files)>1 or result.get("nextPageToken"): raise RuntimeError("Ambiguous checkpoint")
        return files[0]["id"] if files else None
    def put(self,name,payload):
        fid=self.find(name)
        if fid:
            if self.call(self.base+'/'+fid+'?alt=media') == payload: return
            raise RuntimeError('Existing checkpoint differs; refusing overwrite')
        if not fid:
            body={"name":name,"mimeType":"application/octet-stream"}
            import re
            match=re.fullmatch(r"fasih-v1-g([1-4])-[0-9a-f]{64}(?:-split-ar-v2)?(?:-p[0-9a-f]{16})?\.(mp3|json)",name)
            if match:
                from organize_drive import folder
                root=folder("Fasih-TTS-Generated-Audio")
                grade=int(match[1])
                body["parents"]=[folder(["01 - We Can 1","02 - We Can 2","03 - We Can 3","04 - Top Goal 1"][grade-1],root)]
            fid=json.loads(self.call(self.base,json.dumps(body).encode()))["id"]
        self.call("https://www.googleapis.com/upload/drive/v3/files/"+fid+"?uploadType=media",payload,"PATCH","application/octet-stream")
        if self.call(self.base+"/"+fid+"?alt=media")!=payload: raise RuntimeError("Checkpoint verification failed")
    def get(self,name):
        fid=self.find(name)
        return self.call(self.base+"/"+fid+"?alt=media") if fid else None
    def select_prefix(self,prefix,profile):
        # Preserve legacy pairs; use deterministic profile-specific names for conflicts.
        raw=self.get(prefix+".json")
        audio=self.get(prefix+".mp3")
        if raw and audio:
            try:
                meta=json.loads(raw)
                if meta.get("profile")==profile and hashlib.sha256(audio).hexdigest()==meta.get("sha256"):
                    return prefix
            except (ValueError,TypeError): pass
        if raw is None and audio is None: return prefix
        return prefix+"-p"+hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()[:16]
    def save_clip(self,grade,key,output):
        output=Path(output)
        audio=(output/(key+".mp3")).read_bytes()
        meta=json.loads((output/(key+".json")).read_text())
        if hashlib.sha256(audio).hexdigest()!=meta["sha256"]: raise RuntimeError("Local checksum mismatch")
        prefix=f"fasih-v1-g{grade}-{key}" + ("-split-ar-v2" if meta.get("profile",{}).get("renderer")=="split-ar-v2" else "")
        prefix=self.select_prefix(prefix,meta["profile"])
        self.put(prefix+".mp3",audio)
        self.put(prefix+".json",json.dumps(meta,sort_keys=True).encode())
    def restore_clip(self,grade,key,output,profile):
        prefix=f"fasih-v1-g{grade}-{key}" + ("-split-ar-v2" if profile.get("renderer")=="split-ar-v2" else "")
        prefix=self.select_prefix(prefix,profile)
        raw=self.get(prefix+".json")
        if not raw: return False
        meta=json.loads(raw)
        if meta.get("profile")!=profile: return False
        audio=self.get(prefix+".mp3")
        if audio is None or hashlib.sha256(audio).hexdigest()!=meta.get("sha256"): return False
        output=Path(output); output.mkdir(parents=True,exist_ok=True)
        for suffix,data in ((".mp3",audio),(".json",raw)):
            target=output/(key+suffix); tmp=target.with_suffix(target.suffix+".tmp")
            tmp.write_bytes(data); tmp.replace(target)
        return True
