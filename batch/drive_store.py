"""OAuth drive.file storage; never log credentials or curriculum content."""
import os, json, hashlib, uuid, urllib.request as u, urllib.parse as p
from pathlib import Path

class DriveStore:
    def __init__(self):
        self.token=None
        self._indexes={}
        self._folders={}
        self.base="https://www.googleapis.com/drive/v3/files"
    def refresh(self):
        data=p.urlencode(dict(client_id=os.environ["DRIVE_CLIENT_ID"],client_secret=os.environ["DRIVE_CLIENT_SECRET"],refresh_token=os.environ["DRIVE_REFRESH_TOKEN"],grant_type="refresh_token")).encode()
        with u.urlopen(u.Request("https://oauth2.googleapis.com/token",data=data),timeout=60) as r:
            self.token=json.load(r)["access_token"]
    def call(self,url,data=None,method=None,ctype="application/json"):
        if not self.token: self.refresh()
        import time
        # Reads are safe to retry; writes are never blindly retried after an uncertain response.
        safe_read=(method in (None,"GET") and data is None)
        refreshed=False
        for attempt in range(4 if safe_read else 2):
            try:
                with u.urlopen(u.Request(url,data=data,method=method,headers={"Authorization":"Bearer "+self.token,"Content-Type":ctype}),timeout=90) as r:
                    return r.read()
            except u.HTTPError as e:
                if e.code==401 and not refreshed:
                    self.refresh(); refreshed=True; continue
                if safe_read and e.code in (408,429,500,502,503,504) and attempt<3:
                    print("DRIVE_READ_RETRY",attempt+1,flush=True)
                    time.sleep(2**(attempt+1)); continue
                raise RuntimeError(f"Drive HTTP {e.code}") from None
            except (TimeoutError,ConnectionError,u.URLError):
                if safe_read and attempt<3:
                    print("DRIVE_READ_RETRY",attempt+1,flush=True)
                    time.sleep(2**(attempt+1)); continue
                raise
        raise RuntimeError("Drive retry limit reached")
    def find(self,name,live=False):
        import re
        match=re.fullmatch(r"fasih-v1-g([1-5])-[0-9a-f]{64}(?:-split-ar-v2)?\.(mp3|json)",name)
        if match and not live:
            grade=int(match[1])
            if grade not in self._indexes:
                index={}; token=None; seen=set()
                while True:
                    params={"q":f"trashed = false and name contains 'fasih-v1-g{grade}-'","fields":"nextPageToken,incompleteSearch,files(id,name)","pageSize":1000}
                    if token: params["pageToken"]=token
                    result=json.loads(self.call(self.base+"?"+p.urlencode(params)))
                    if result.get("incompleteSearch"): raise RuntimeError("Incomplete Drive index; refusing generation")
                    for item in result["files"]:
                        index.setdefault(item["name"],set()).add(item["id"])
                    token=result.get("nextPageToken")
                    if not token: break
                    if token in seen: raise RuntimeError("Repeated Drive page token")
                    seen.add(token)
                self._indexes[grade]=index
                print("DRIVE_INDEX",grade,"names",len(index),flush=True)
            ids=self._indexes[grade].get(name,set())
            if len(ids)>1: raise RuntimeError("Ambiguous checkpoint")
            return next(iter(ids),None)
        q="trashed = false and name = '"+name+"'"
        result=json.loads(self.call(self.base+"?"+p.urlencode({"q":q,"fields":"files(id,name),nextPageToken","pageSize":100})))
        files=result["files"]
        if len(files)>1 or result.get("nextPageToken"): raise RuntimeError("Ambiguous checkpoint")
        return files[0]["id"] if files else None
    def put(self,name,payload):
        fid=self.find(name,live=True)
        if fid:
            if self.call(self.base+'/'+fid+'?alt=media') == payload: return
            raise RuntimeError('Existing checkpoint differs; refusing overwrite')
        if not fid:
            body={"name":name,"mimeType":"application/octet-stream"}
            import re
            match=re.fullmatch(r"fasih-v1-g([1-5])-[0-9a-f]{64}(?:-split-ar-v2)?\.(mp3|json)",name)
            if match:
                from organize_drive import folder
                grade=int(match[1])
                if grade not in self._folders:
                    root=folder("Fasih-TTS-Generated-Audio")
                    self._folders[grade]=folder(["01 - We Can 1","02 - We Can 2","03 - We Can 3","04 - Top Goal 1","05 - Top Goal 2"][grade-1],root)
                body["parents"]=[self._folders[grade]]
            boundary="fasih_"+uuid.uuid4().hex
            sep=("--"+boundary+"\r\n").encode()
            multipart=(sep+b"Content-Type: application/json; charset=UTF-8\r\n\r\n"+json.dumps(body).encode()+b"\r\n"+sep+b"Content-Type: application/octet-stream\r\n\r\n"+payload+b"\r\n"+("--"+boundary+"--\r\n").encode())
            try:
                fid=json.loads(self.call("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",multipart,"POST","multipart/related; boundary="+boundary))["id"]
            except (TimeoutError,ConnectionError,u.URLError):
                # The upload may have succeeded before its response was lost.
                # Recover only by finding and verifying identical bytes; never resend blindly.
                import time
                for delay in (2,4,8):
                    time.sleep(delay)
                    fid=self.find(name,live=True)
                    if fid: break
                if not fid: raise RuntimeError("Uncertain Drive upload; refusing blind retry") from None
                print("DRIVE_UPLOAD_RECOVERED",flush=True)
        if self.call(self.base+"/"+fid+"?alt=media")!=payload: raise RuntimeError("Checkpoint verification failed")
        for grade,index in self._indexes.items():
            if name.startswith(f"fasih-v1-g{grade}-"):
                index.setdefault(name,set()).add(fid)
    def get(self,name):
        fid=self.find(name)
        return self.call(self.base+"/"+fid+"?alt=media") if fid else None
    def save_clip(self,grade,key,output):
        output=Path(output)
        audio=(output/(key+".mp3")).read_bytes()
        meta=json.loads((output/(key+".json")).read_text())
        if hashlib.sha256(audio).hexdigest()!=meta["sha256"]: raise RuntimeError("Local checksum mismatch")
        prefix=f"fasih-v1-g{grade}-{key}" + ("-split-ar-v2" if meta.get("profile")=="split-ar-v2" else "")
        base=f"fasih-v1-g{grade}-{key}"
        for candidate in (base,base+"-split-ar-v2"):
            for ext in (".mp3",".json"):
                if self.find(candidate+ext,live=True):
                    raise RuntimeError("Existing checkpoint appeared after indexing; refusing duplicate")
        self.put(prefix+".mp3",audio)
        self.put(prefix+".json",json.dumps(meta,sort_keys=True).encode())
    def restore_clip(self,grade,key,output,profile):
        # Both historical naming variants belong to the same immutable clip.
        base=f"fasih-v1-g{grade}-{key}"
        prefixes=(base,base+"-split-ar-v2")
        present=False
        for prefix in prefixes:
            try:
                raw=self.get(prefix+".json")
                audio=self.get(prefix+".mp3")
            except RuntimeError as e:
                if str(e)=="Ambiguous checkpoint":
                    raise RuntimeError("Existing duplicate checkpoint; refusing regeneration") from None
                raise
            if raw is None and audio is None: continue
            present=True
            if not raw or not audio: continue
            try: meta=json.loads(raw)
            except (ValueError,TypeError): continue
            if not isinstance(meta,dict): continue
            if meta.get("profile")!=profile: continue
            if hashlib.sha256(audio).hexdigest()!=meta.get("sha256"): continue
            output=Path(output); output.mkdir(parents=True,exist_ok=True)
            for suffix,data in ((".mp3",audio),(".json",raw)):
                target=output/(key+suffix); tmp=target.with_suffix(target.suffix+".tmp")
                tmp.write_bytes(data); tmp.replace(target)
            return True
        if present: raise RuntimeError("Existing checkpoint incomplete or incompatible; refusing regeneration")
        return False
