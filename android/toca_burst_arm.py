"""Verify the ARM64 serial VIF1 loop, including every non-relocated word in each linked pilot."""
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
from rig_report import save_audit
import toca_burst
from toca_samples import executable


STREAM="6a8c53a58c76ccf333f3dda166b5596662749153f8dbb33209419da94125a4c8"
SRC=toca_burst.SRC


def inspect(listing):
    text=listing.decode()
    sections=re.split(r"^Disassembly of section ",text,flags=re.M)
    hot,=[s for s in sections if re.search(r"^0+ <.*::serial_run\(",s,re.M)]
    rows=re.findall(r"^ +([0-9a-f]+):\s+([0-9a-f]{8})\s+(.+)$",hot,re.M)
    relocs={int(v,16) for v in re.findall(r"([0-9a-f]{16}):\s+R_AARCH64_",hot)}
    calls=re.findall(r"R_AARCH64_(?:CALL26|JUMP26)\s+([^( \n]+)",hot)
    if (not rows or [int(a,16) for a,_,_ in rows]!=list(range(0,len(rows)*4,4)) or
            not relocs or max(relocs)>=len(rows)*4 or any(n%4 for n in relocs) or
            any(name+"(" in text for name in ("burst_flush","burst_words","serial_write","toca_unpack::write")) or
            any(name not in hot for name in ("sshll","ushll","g_vu1_mem","toca_unpack::hits","data_words","execute")) or
            "ps2::gs::queue::vu_active" in calls or "ps2::vu::tpc" not in calls or
            not calls.count("ps2::vu::run")==calls.count("ps2::vu::set_tops")>=1):
        raise ValueError("unexpected serial VIF1 command or deferred VU path")
    data=b"".join(struct.pack("<I",int(word,16)) for _,word,_ in rows)
    return data,dict(instructions=len(rows),stack=hot.count("[sp"),relocations=sorted(relocs),calls=calls,
                     text=hashlib.sha256(data).hexdigest())


def build():
    root=Path.cwd()
    out=root/"ordered-host"
    base=root/"engine/runtime/src"
    ndk=root/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
    prior=out/"arm-stream-v1.json"
    if file_hash(prior)!=STREAM: raise ValueError("wrong stream reference")
    stream=json.loads(prior.read_bytes())
    proof=out/"arm-unpack-v1.json"
    if file_hash(proof)!=stream["prior"] or file_hash(SRC/"toca_stream.py")!=stream["stream"]:
        raise ValueError("different stream v1 generator")
    control=json.loads(proof.read_bytes())
    cc,*flags=control["command"]
    for path in (base,ndk/cc,out,SRC,*(Path(f[2:]) for f in flags if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if (subprocess.check_output([ndk/cc,"--version"],text=True).splitlines()[0]!=control["version"] or
            file_hash(base/"vif.cpp")!=control["sources"]["vif"] or
            file_hash(SRC/"toca_unpack.hpp")!=control["sources"]["decoder"]):
        raise ValueError("changed NDK or VIF1 control")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)
        toca_burst.generate(base,work)
        subprocess.run([ndk/cc,*flags],cwd=work,check=True)
        listing=subprocess.check_output([ndk/"llvm-objdump","-drC","vif.cpp.o"],cwd=work)
        # Clang addresses all three counters through .L_MergedGlobals.
        symbols=subprocess.check_output([ndk/"llvm-nm","-CS","--defined-only","vif.cpp.o"],cwd=work,text=True)
        counters=re.findall(r"^([0-9a-f]+) 0*8 b ps2::vif::\(anonymous namespace\)::burst_(cycles|fences|starts)$",
                            symbols,re.M)
        if len(set(a for a,_ in counters))!=3 or len(set(k for _,k in counters))!=3:
            raise ValueError("missing separate serial counters")
        files={k:file_hash(work/k) for k in stream["files"]}
    _,info=inspect(listing)
    if files["toca_unpack.hpp"]!=stream["files"]["toca_unpack.hpp"]:
        raise ValueError("different inlined UNPACK helper")
    archive=out/"arm-burst-v1.asm.gz"
    if not archive.exists():
        with gzip.GzipFile(archive,"xb",mtime=0) as f: f.write(listing)
    if gzip.decompress(archive.read_bytes())!=listing: raise ValueError("changed ARM64 listing")
    receipt=out/"arm-burst-v1.json"
    save_audit(receipt,dict(prior=STREAM,generator=file_hash(SRC/"toca_burst.py"),files=files,
                            disassembly=hashlib.sha256(listing).hexdigest(),counters={k:a for a,k in counters},loop=info))
    print(file_hash(receipt),files,info["instructions"],info["stack"],len(info["relocations"]))


def locate(code,loop,relocs):
    """Find one aligned function, ignoring only words modified by the linker."""
    pieces=[]
    start=0
    for end in [*relocs,len(loop)]:
        if start<end: pieces.append((start,loop[start:end]))
        start=end+4
    offset,pattern=max(pieces,key=lambda p:len(p[1]))
    i=code.find(pattern)
    at=i-offset
    if (len(pattern)<64 or at<0 or at%4 or at+len(loop)>len(code) or code.find(pattern,i+1)>=0 or
            any(code[at+s:at+s+len(data)]!=data for s,data in pieces)):
        raise ValueError("different or ambiguous linked burst loop")
    return at


def linked(stage,game,digest):
    source=stage/"ordered-host/arm-burst-v1.json"
    proof=json.loads(source.read_bytes())
    listing=gzip.decompress((source.parent/"arm-burst-v1.asm.gz").read_bytes())
    loop,info=inspect(listing)
    if (not re.fullmatch("[0-9a-f]{64}",digest) or proof["prior"]!=STREAM or proof["loop"]!=info or
            file_hash(SRC/"toca_burst.py")!=proof["generator"] or hashlib.sha256(listing).hexdigest()!=proof["disassembly"]):
        raise ValueError("different burst source or object listing")
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    apk=root/(game+"-ordered.apk")
    if file_hash(apk)!=digest: raise ValueError("different burst pilot")
    with zipfile.ZipFile(apk) as z: native=z.read("lib/arm64-v8a/libpilot.so")
    segment=executable(native)
    phoff=struct.unpack_from("<Q",native,32)[0]
    off,=[offset for i in range(struct.unpack_from("<H",native,56)[0])
          for kind,flags,offset,addr in [struct.unpack_from("<IIQQ",native,phoff+56*i)]
          if kind==1 and flags&1 and addr==segment["lo"]]
    at=locate(native[off:off+segment["hi"]-segment["lo"]],loop,info["relocations"])
    target=root/"linked-burst-v1.json"
    save_audit(target,dict(apk=digest,arm=file_hash(source),segment=segment,pc=at+segment["lo"],
                           checked=info["instructions"]-len(info["relocations"])))
    return file_hash(target),at+segment["lo"]


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--linked",nargs=3,metavar=("STAGE","GAME","APK_SHA256"))
    args=p.parse_args()
    if args.linked:
        stage,game,digest=args.linked
        if game not in ("toca2","toca3"): p.error("choose toca2 or toca3")
        print(game,*linked(Path(stage),game,digest))
    else: build()
