"""Reproduce the NDK scanner and locate its relocation-free tag loop in both signed pilots."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

from pilot_manifest import file_hash
import pilot_gs
from rig_report import save_audit
from sound_audit import PATH1_APKS
import toca_path1
from toca_samples import executable


def inspect(asm):
    seen={}
    for section in re.split("^Disassembly of section ",asm.decode(),flags=re.M):
        m=re.search(r"^0+ <ps2::gif::\(anonymous namespace\)::(out|scan_here|scan)\(",section,re.M)
        if not m: continue
        name=m[1]
        rows=re.findall(r"^ +([0-9a-f]+):\s+([0-9a-f]{8})\s+(.+)$",section,re.M)
        if name in seen or not rows or [int(a,16) for a,_,_ in rows]!=list(range(0,len(rows)*4,4)):
            raise ValueError("unexpected GIF function extent")
        calls=re.findall(r"R_AARCH64_(?:CALL26|JUMP26)\s+([^\n]+)",section)
        code=b"".join(struct.pack("<I",int(word,16)) for _,word,_ in rows)
        info=seen[name]=dict(instructions=len(rows),stack=section.count("[sp"),calls=calls,
                             code=hashlib.sha256(code).hexdigest())
        if name=="scan":
            if not all(s in section for s in ("keep_path1","gs::note_transfer","gs::frame_set","gs::signal")):
                raise ValueError("missing fallback callbacks")
        elif "toca_path1::enabled" in section:
            if not all(s in section for s in ("gs_probe::replaying","toca_path1::accepted","14scanER")):
                raise ValueError("missing scanner control or fallback")
            lo,=[int(a,16) for a,_,op in rows if "#0x7fff" in op]
            hi,=[int(a,16)+4 for a,_,op in rows if "#0x4b" in op]
            relocs=[int(v,16) for v in re.findall(r"([0-9a-f]{16}):\s+R_AARCH64_",section)]
            if (not any(lo<int(a,16)<hi and "#0x512" in op for a,_,op in rows) or
                    any(lo<=r<hi for r in relocs) or hi-lo<64):
                raise ValueError("missing or relocated PACKED / A+D loop")
            info.update(start=lo,loop=code[lo:hi].hex())
    return seen


def build():
    root=Path.cwd()
    out=root/"ordered-host"
    ndk=root/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
    reference=out/"arm-unpack-v1.json"
    if file_hash(reference)!="4268821def637c2cab22e95075356285b870d8a3bac3d7570c82fdcba2764178":
        raise ValueError("different NDK build options")
    prior=json.loads(reference.read_bytes())
    cc,*flags=prior["command"][:-4]
    gif=root/"engine/runtime/src/gs/gif.cpp"
    src=toca_path1.SRC
    for p in (out,ndk/cc,gif,src,*(Path(f[2:]) for f in flags if f.startswith("-I"))):
        if not p.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native scanner input")
    if (file_hash(gif)!=toca_path1.GIF or
            subprocess.check_output([ndk/cc,"--version"],text=True).splitlines()[0]!=prior["version"]):
        raise ValueError("changed scanner or compiler")
    command=[cc,*flags,"-c","gif.cpp","-o","gif.cpp.o"]
    stock=pilot_gs.gif(gif.read_text())
    arms={}
    for name,text in (("stock",stock),("path1",toca_path1.patch(stock))):
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            work=Path(tmp)
            (work/"gif.cpp").write_text(text)
            subprocess.run([ndk/cc,*command[1:]],cwd=work,check=True)
            asm=subprocess.check_output([ndk/"llvm-objdump","-drC","gif.cpp.o"],cwd=work)
            arm=dict(source=file_hash(work/"gif.cpp"),object=file_hash(work/"gif.cpp.o"),
                     disassembly=hashlib.sha256(asm).hexdigest(),functions=inspect(asm))
        archive=out/f"arm-path1-{name}-v1.asm.gz"
        if not archive.exists():
            with gzip.GzipFile(archive,"xb",mtime=0) as f: f.write(asm)
        if gzip.decompress(archive.read_bytes())!=asm: raise ValueError("changed NDK listing")
        arms[name]=arm
    a,b=[arm["functions"] for arm in arms.values()]
    if (set(a)!={"scan","out"} or set(b)!={*a,"scan_here"} or a["scan"]!=b["scan"] or
            any("loop" not in b[k] for k in ("out","scan_here")) or
            sum("19scan_here" in c for c in b["out"]["calls"])!=2):
        raise ValueError("changed original scan or candidate entry points")
    target=out/"arm-path1-v1.json"
    save_audit(target,dict(command=command,version=prior["version"],gif=toca_path1.GIF,
                           generator=file_hash(src/"toca_path1.py"),helper=file_hash(src/"toca_path1.hpp"),
                           probe=file_hash(src/"pilot_gs.py"),**arms))
    print(target,file_hash(target),{k:(v["instructions"],v["stack"]) for k,v in b.items()})


def linked(stage):
    source=stage/"ordered-host/arm-path1-v1.json"
    if file_hash(source)!="0ccb450fcbed69adaffddef17b7716941565df1114f0d65c844be4520bbc589a":
        raise ValueError("unmatched NDK PATH1 receipt")
    proof=json.loads(source.read_bytes())
    listing=gzip.decompress((source.parent/"arm-path1-path1-v1.asm.gz").read_bytes())
    if (hashlib.sha256(listing).hexdigest()!=proof["path1"]["disassembly"] or
            inspect(listing)!=proof["path1"]["functions"]):
        raise ValueError("wrong PATH1 listing")
    # The 100-byte inner loop occurs twice. Include its own exit branch
    # immediately before the tag load to distinguish the two call sites.
    patterns={}
    for key in ("out","scan_here"):
        record=proof["path1"]["functions"][key]
        section,=[s for s in listing.decode().split("Disassembly of section ")
                  if f"<ps2::gif::(anonymous namespace)::{key}(" in s]
        start=record["start"]
        rows=re.findall(r"^ +([0-9a-f]+):\s+([0-9a-f]{8})\s+(.+)$",section,re.M)
        prefix=[(word,op.split()[0]) for a,word,op in rows if start-20<=int(a,16)<start]
        if [op for _,op in prefix]!=["b.eq","ldp","add","sub","lsr"]:
            raise ValueError("unexpected loop entry")
        patterns[key]=b"".join(struct.pack("<I",int(w,16)) for w,_ in prefix)+bytes.fromhex(record["loop"])
    if patterns["out"]==patterns["scan_here"]: raise ValueError("indistinguishable loop sites")
    for game,digest in PATH1_APKS.items():
        root=toca_path1.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
        apk=root/(game+"-ordered.apk")
        if file_hash(apk)!=digest: raise ValueError("different PATH1 pilot")
        with zipfile.ZipFile(apk) as z: native=z.read("lib/arm64-v8a/libpilot.so")
        segment=executable(native)
        phoff=struct.unpack_from("<Q",native,32)[0]
        off,=[offset for i in range(struct.unpack_from("<H",native,56)[0])
              for kind,flags,offset,addr in [struct.unpack_from("<IIQQ",native,phoff+56*i)]
              if kind==1 and flags&1 and addr==segment["lo"]]
        code=native[off:off+segment["hi"]-segment["lo"]]
        matches={}
        for key,pattern in patterns.items():
            pc=code.find(pattern)
            if len(pattern)<64 or pc<0 or pc%4 or code.count(pattern)!=1:
                raise ValueError(f"{game}: ambiguous or missing {key} loop")
            matches[key]=dict(pc=pc+segment["lo"],size=len(pattern),sha256=hashlib.sha256(pattern).hexdigest())
        target=root/"linked-path1-v1.json"
        save_audit(target,dict(apk=digest,arm=file_hash(source),segment=segment,matches=matches))
        print(game,file_hash(target),matches)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--linked",type=Path,help="Verify the two private Windows APK archives against this Linux stage")
    args=p.parse_args()
    if args.linked: linked(args.linked)
    else: build()
