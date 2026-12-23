"""Replay decoded SS1 worker journals through the compact transport under sanitizers."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from gs_audit import maps
from pilot_manifest import file_hash
from wrc_lineage import decode,LEAF
from wrc_wire import cached_mesh,system


def run(path,resource_dir=None):
    source=Path(__file__).parent.resolve()
    m=json.loads((path/"run.json").read_text())
    report=json.loads((path/"lineage.json").read_text())
    for name,digest in m["wrc_trace"].items():
        if file_hash(path/name)!=digest: raise ValueError("changed worker journal")
    with ExitStack() as stack:
        gif=maps(stack,path/"wrc-path1.bin")
        raw=maps(stack,path/"wrc-lineage.bin")
        stats,t=decode(raw,(path/"runtime-waits.txt").read_text(),gif,unseen="14800" in report["oracles"])
        if stats!=report["receipt"]: raise ValueError("unverified worker journal")
        tmp=stack.enter_context(tempfile.TemporaryDirectory(dir="."))
        exe=Path(tmp).resolve()/"wire"
        (exe.parent/"wire_mesh.hpp").write_text(cached_mesh((source/"native_strip.hpp").read_text()))
        # Exercise the actual staged pre-switch policy with real queue headers.
        staged=system(Path("engine-wrc/runtime/src/system.cpp").read_text())
        start=staged.index("            if(h.type==gs::queue::kVblank) wrc_wire::tx.field=")
        end=staged.index("            const auto before=wrc_wire::profile()",start)
        (exe.parent/"wire_reset.hpp").write_text(staged[start:end])
        resources=["-resource-dir",resource_dir] if resource_dir else []
        subprocess.run(["clang++-18",*resources,"-std=c++20","-ffp-contract=off","-O2","-fsanitize=undefined,address",
                        "-Iengine-wrc/runtime/include","-Iengine-wrc/runtime/src","-I"+str(exe.parent),"-I"+str(source),
                        "-fno-sanitize-recover=all",source/"check_wrc_wire.cpp","engine-wrc/runtime/src/gs/queue.cpp",
                        "-pthread","-o",exe],check=True)
        with subprocess.Popen([exe],stdin=subprocess.PIPE) as p:
            at=0
            for i,k in enumerate(t["kicks"]):
                row=t["programs"].get(k[1])
                if row[4]!=LEAF: continue
                field,words,offset,_,_=t["received"][i]
                n=row[11]
                end=at+16+32*n
                parent=t["programs"].get(row[1])
                if parent[3:5]==(0x1810,0x5C820F12789286BC):
                    if field!=row[0] or words!=5+3*n or row[12]!=2*n+1:
                        raise ValueError("missing deferred packet or object provenance")
                    p.stdin.write(struct.pack("<3I",field,n,words))
                    p.stdin.write(t["leaf_bytes"][at:end])
                    p.stdin.write(gif[offset:offset+16*words])
                at=end
            if at!=len(t["leaf_bytes"]): raise ValueError("unused VU inputs")
            p.stdin.close()
            if p.wait(): raise ValueError("compact SS1 codec failed")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace",type=Path)
    parser.add_argument("--resource-dir",type=Path,help="Clang 18 resource tree with compiler-rt")
    args=parser.parse_args()
    run(args.trace,args.resource_dir)
