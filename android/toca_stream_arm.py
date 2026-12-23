"""Reproduce the NDK VIF1 object with the same options as the earlier write-only probe."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from pilot_manifest import file_hash
from rig_report import save_audit
import toca_stream


def build():
    root=Path.cwd()
    out=root/"ordered-host"
    base=root/"engine/runtime/src"
    ndk=root/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
    proof=out/"arm-unpack-v1.json"
    if file_hash(proof)!="4268821def637c2cab22e95075356285b870d8a3bac3d7570c82fdcba2764178":
        raise ValueError("unverified write-only command")
    prior=json.loads(proof.read_text())
    src=toca_stream.SRC
    inputs=dict(generator=src/"toca_unpack.py",decoder=src/"toca_unpack.hpp",vif=base/"vif.cpp")
    if {k:file_hash(v) for k,v in inputs.items()}!=prior["sources"]:
        raise ValueError("changed reference UNPACK source")
    cc,*flags=prior["command"]
    if cc!="aarch64-linux-android28-clang++" or flags[-4:]!=["-c","vif.cpp","-o","vif.cpp.o"]:
        raise ValueError("different NDK target")
    for path in [src,base,out,ndk,*[Path(s[2:]) for s in flags if s.startswith("-I")]]:
        if not path.resolve(strict=True).is_relative_to(Path.home()):
            raise ValueError("non-native compiler input")
    if subprocess.check_output([ndk/cc,"--version"],text=True).splitlines()[0]!=prior["version"]:
        raise ValueError("different NDK")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)
        toca_stream.generate(base,work)
        subprocess.run([ndk/cc,*flags],cwd=work,check=True)
        asm=subprocess.check_output([ndk/"llvm-objdump","-drC","--no-show-raw-insn","vif.cpp.o"],cwd=work)
        hashes={k:file_hash(work/k) for k in ("vif.cpp","toca_unpack.hpp","vif.cpp.o")}
    text=asm.decode("ascii")
    sections=re.split(r"^Disassembly of section ",text,flags=re.M)
    hot,=[s for s in sections if re.search(r"^0+ <.*::serial_run\(",s,re.M)]
    calls=re.findall(r"R_AARCH64_(?:CALL26|JUMP26)\s+([^( \n]+)",hot)
    ops=Counter(re.findall(r"^ +[0-9a-f]+:\s+([a-z0-9]+)\s",hot,re.M))
    if ("toca_unpack::write(" in text or "serial_write(" in text or not ops["sshll"] or not ops["ushll"] or
            "toca_unpack::hits" not in hot or "g_vu1_mem" not in hot):
        raise ValueError("missing inlined serial path or color conversions")
    archive=out/"arm-stream-v1.asm.gz"
    if not archive.exists():
        with gzip.GzipFile(archive,"xb",mtime=0) as f: f.write(asm)
    with gzip.open(archive,"rb") as f:
        if f.read()!=asm: raise ValueError("changed NDK disassembly")
    target=out/"arm-stream-v1.json"
    save_audit(target,dict(prior=file_hash(proof),stream=file_hash(src/"toca_stream.py"),files=hashes,
                           disassembly=hashlib.sha256(asm).hexdigest(),instructions=ops,calls=calls))
    print(target,file_hash(target),calls)


if __name__=="__main__": build()
