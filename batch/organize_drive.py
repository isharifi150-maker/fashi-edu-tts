import json,re
from drive_store import DriveStore
from urllib.parse import urlencode

s=DriveStore()
MIME="application/vnd.google-apps.folder"
def folder(name,parent=None):
    q=f"trashed = false and mimeType = '{MIME}' and name = '{name}'"
    if parent: q+=f" and '{parent}' in parents"
    d=json.loads(s.call(s.base+"?"+urlencode({"q":q,"fields":"files(id),nextPageToken"})))
    if len(d["files"])>1 or d.get("nextPageToken"): raise RuntimeError("Ambiguous folder")
    if d["files"]: return d["files"][0]["id"]
    body={"name":name,"mimeType":MIME}
    if parent: body["parents"]=[parent]
    return json.loads(s.call(s.base,json.dumps(body).encode()))["id"]
def main():
    root=folder("Fasih-TTS-Generated-Audio")
    grades={i:folder(name,root) for i,name in enumerate(["01 - We Can 1","02 - We Can 2","03 - We Can 3","04 - Top Goal 1"],1)}
    for name in ["Shared-Audio","Slide-Indexes","Production-Reports"]: folder(name,root)
    files=[]; token=None
    while True:
        params={"q":"trashed = false and name contains 'fasih-v1-g'","fields":"nextPageToken,files(id,name,parents)","pageSize":1000}
        if token: params["pageToken"]=token
        d=json.loads(s.call(s.base+"?"+urlencode(params)))
        files.extend(d["files"]); token=d.get("nextPageToken")
        if not token: break
    moved=0
    for f in files:
        m=re.fullmatch(r"fasih-v1-g([1-4])-[0-9a-f]{64}\.(mp3|json)",f["name"])
        if not m: continue
        target=grades[int(m[1])]
        old=f.get("parents",[])
        if target in old: continue
        params={"addParents":target,"fields":"id,parents"}
        if old: params["removeParents"]=",".join(old)
        d=json.loads(s.call(s.base+"/"+f["id"]+"?"+urlencode(params),b"{}","PATCH"))
        if d["id"]!=f["id"] or target not in d["parents"]: raise RuntimeError("Move verification failed")
        moved+=1
    print("Verified moves:",moved)
if __name__=="__main__": main()
