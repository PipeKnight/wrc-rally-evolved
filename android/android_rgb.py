"""Android display acceptance. Only decoded RGB samples qualify for this comparison."""
import re
import zipfile
from pilot_manifest import file_hash
from rig_report import save_audit


POLICY="android-rgb-v2"
LIMIT=20  # Exclusive, per channel, on an 8-bit scale.
MAX_PERCENT=1  # Inclusive, per image. Never pool unrelated pictures or planes.


def allowance(width,height):
    if min(width,height)<=0: raise ValueError("invalid RGB extent")
    return width*height*MAX_PERCENT//100


def measure(reference,actual,width,height):
    if min(width,height)<=0 or len(reference)!=len(actual) or len(actual)!=3*width*height:
        raise ValueError("incomplete or different RGB extent")
    result=dict(different=0,outside=0,maximum=0)
    if reference==actual: return result
    for i in range(0,len(actual),3):
        if reference[i:i+3]==actual[i:i+3]: continue
        error=max(abs(reference[j]-actual[j]) for j in range(i,i+3))
        if not result["different"] or error>result["maximum"] or error>=LIMIT and not result["outside"]:
            point=dict(x=i//3%width,y=i//3//width,expected=reference[i:i+3].hex(),actual=actual[i:i+3].hex())
            if not result["different"]: result["first"]=point
            if error>result["maximum"]: result.update(maximum=error,peak=point)
            if error>=LIMIT and not result["outside"]: result["first_outside"]=point
        result["different"]+=1
        result["outside"]+=error>=LIMIT
    return result


def record(path,reference,extent,pictures,*,require=True):
    if not pictures: raise ValueError("missing Android RGB comparisons")
    cap=allowance(*extent)
    size=extent[0]*extent[1]
    for r in pictures.values():
        if (not 0<=r["outside"]<=r["different"]<=size or not 0<=r["maximum"]<=255 or
                bool(r["different"])!=bool(r["maximum"]) or bool(r["outside"])!=(r["maximum"]>=LIMIT)):
            raise ValueError("inconsistent RGB measurements")
    failed={f:r["outside"] for f,r in pictures.items() if r["outside"]>cap}
    result=dict(policy=POLICY,exclusive_limit=LIMIT,reference=reference.name,extent=list(extent),
                max_percent=MAX_PERCENT,allowed_per_image=cap,worst_outside=max(r["outside"] for r in pictures.values()),
                different=sum(r["different"] for r in pictures.values()),outside=sum(r["outside"] for r in pictures.values()),
                failed=failed,
                maximum=max(r["maximum"] for r in pictures.values()),passed=not failed,pictures=pictures)
    save_audit(path/f"{POLICY}-{reference.name}.json",result)
    if require and failed:
        raise ValueError(f"{path.name}: more than {cap} pixels with RGB delta >= {LIMIT} by field: {failed}")
    return result


def compare_pngs(reference,path,names,extent,*,subset=False):
    """Keep control and candidate hashes distinct, including on an accepted difference."""
    from osc_picture import phone_rgb,phone_scanlines
    pictures={}
    names=sorted(names)
    if (len(names)!=len(set(names)) or any(not re.fullmatch(r"test-\d+\.png",name) for name in names) or
            any(not (set(names)<={p.name for p in root.glob("test-*.png")} if subset else
                     set(names)=={p.name for p in root.glob("test-*.png")}) for root in (reference,path))):
        raise ValueError("missing, repeated or unexpected Android pictures")
    for name in names:
        left,right=reference/name,path/name
        expected,actual=file_hash(left),file_hash(right)
        if expected==actual:
            # Identical, valid scanlines have identical predictors at each pixel.
            phone_scanlines(left,*extent)
            details=dict(different=0,outside=0,maximum=0)
        else:
            details=measure(phone_rgb(left,*extent),phone_rgb(right,*extent),*extent)
        pictures[name]=dict(expected_sha256=expected,actual_sha256=actual,**details)
    return record(path,reference,extent,pictures)


def ordered_report(apk,text,first,mode):
    """Distinguish archived byte-exact TOCA drivers from RGB-aware verification."""
    rows=[line for line in text.splitlines() if "[gs-rgb" in line]
    enabled=False
    if mode not in (0,4) and first in (5480,6100,8700,9350):
        with zipfile.ZipFile(apk) as z:
            native=z.read("lib/arm64-v8a/libpilot.so")
            enabled=b"[gs-rgb] limit=" in native
            if b"[gs-rgb-v2] field=" in native: return plane_report(rows,first)
    if not enabled:
        if rows: raise ValueError("unexpected RGB receipt from an exact driver")
        return None
    match=re.fullmatch(r"\[gs-rgb\] limit=(\d+) fields=(\d+) pixels=(\d+) max=(\d+)",rows[0]) if len(rows)==1 else None
    if not match: raise ValueError("missing or duplicate TOCA RGB receipt")
    limit,fields,pixels,peak=map(int,match.groups())
    height=448 if first in (5480,6100) else 512
    if (limit!=LIMIT or fields>104 or not fields<=pixels<=2*512*height*fields
            or peak>=limit or bool(fields)!=bool(peak)):
        raise ValueError("inconsistent TOCA CT32 comparison")
    return dict(policy="android-rgb-v1",exclusive_limit=limit,fields=fields,different=pixels,maximum=peak)


def plane_report(rows,first):
    """Rebuild each page budget from the 104 ordered pairs of CT32 readbacks."""
    if first not in (5480,6100,8700,9350): raise ValueError("unsupported TOCA color layout")
    height=448 if first in (5480,6100) else 512
    pattern=r"\[gs-rgb-v2\] field=(\d+) page=(\d+) pixels=(\d+) outside=(\d+) max=(\d+)"
    if len(rows)!=208: raise ValueError("incomplete TOCA color journal")
    changed={}
    for i,line in enumerate(rows):
        match=re.fullmatch(pattern,line)
        if not match: raise ValueError("bad TOCA plane receipt")
        field,page,pixels,outside,peak=map(int,match.groups())
        if ((field,page)!=(first-3+i//2,i%2) or not outside<=pixels<=512*height or
                outside>allowance(512,height) or peak>255 or bool(pixels)!=bool(peak) or
                bool(outside)!=(peak>=LIMIT)):
            raise ValueError("inconsistent or over-budget TOCA plane")
        if pixels: changed[f"{field}:{page}"]=dict(different=pixels,outside=outside,maximum=peak)
    return dict(policy=POLICY,exclusive_limit=LIMIT,allowed_per_plane=allowance(512,height),
                fields=104,planes=len(rows),changed=changed)
