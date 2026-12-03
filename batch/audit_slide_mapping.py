import sys,json,zipfile,re,collections
from drive_store import DriveStore
g=int(sys.argv[2])
with zipfile.ZipFile(sys.argv[1]) as z:
    slides=json.loads(z.read(f"grade_{g}_lane.json"))
    catalog=json.loads(z.read("clip_catalog.json"))
print("SOURCE_ID_SAMPLES",g, json.dumps([s.get("id") for s in slides[:3]]), "fields", sorted(slides[0]),flush=True)
print("SOURCE_ID_BOUNDARIES",g,json.dumps([s.get("id") for s in slides[::40]]),flush=True)
d=DriveStore()
keys={s["clip"] for slide in slides for s in slide["segments"]}
if keys:
    try: d.find(f"fasih-v1-g{g}-{next(iter(keys))}.mp3")
    except RuntimeError as e:
        if str(e)!="Ambiguous checkpoint": raise
idx=d._indexes.get(g,{})
counts=collections.Counter()
lessons=collections.defaultdict(list)
seen=set()
for slide in slides:
    m=re.fullmatch(r"g([1-5])-u(\d+|welcome)-l(\d+)-s(\d+)",slide.get("id",""))
    if not m or int(m[1])!=g:
        counts["unrecognized_slide_id"]+=1
        continue
    unit="welcome" if m[2]=="welcome" or int(m[2])==0 else str(int(m[2]))
    lesson=f"g{g}/u{unit}/l{int(m[3])}"
    n=int(m[4]); sid=f"{lesson}/s{n:03}"
    if sid in seen: counts["duplicate_slide"]+=1; continue
    seen.add(sid); lessons[lesson].append(n)
    counts["slides"]+=1
    if not slide["segments"]: counts["silent_slides"]+=1
    for s in slide["segments"]:
        k=s["clip"]; counts["segment_refs"]+=1
        if k not in catalog: counts["unknown_clip"]+=1; continue
        base=f"fasih-v1-g{g}-{k}"
        pairs=[(idx.get(base+v+".mp3",set()),idx.get(base+v+".json",set())) for v in ("","-split-ar-v2")]
        if sum(len(a)+len(b) for a,b in pairs)==2 and any(len(a)==len(b)==1 for a,b in pairs):
            counts["unique_pair_refs"]+=1
        elif any(a or b for a,b in pairs): counts["protected_conflict_refs"]+=1
        else: counts["missing_refs"]+=1
for lesson,nums in sorted(lessons.items()):
    ok=nums==list(range(1,len(nums)+1))
    print("LESSON_ID_COUNT",lesson,len(nums),"sequence_ok",ok)
    if not ok: counts["sequence_errors"]+=1
print("MATCH_SUMMARY",g,json.dumps(dict(counts)), "unique_clips",len(keys),"lessons",len(lessons),flush=True)
if any(counts[k] for k in ("unrecognized_slide_id","duplicate_slide","unknown_clip","missing_refs","sequence_errors")): sys.exit(2)
