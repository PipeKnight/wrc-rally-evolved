"""Bind each private ARM64 VU archive to the same generated programs tested on Windows."""
import json
from pathlib import Path
import sys

from pilot_manifest import file_hash
from tokyo import installed,select,staged
from tokyo_desktop import static_build
from tokyo_static import location,vector_table


def build(core,path,stage):
    root,_,inputs=location(path)
    desktop=static_build(core,path)
    selection=staged(core,stage)
    coverage=None if core.game=="txrz" else root.name
    if selection["coverage"]!=coverage or selection["sources"]!=desktop["sources"]:
        raise ValueError("Different Windows and Android EE translation")
    vectors=desktop["vectors"].copy()
    vectors.pop("generator")
    return inputs,dict(game=core.game,elf=core.metadata["elf_sha256"],
                       desktop=path.relative_to(core.output).as_posix(),runner=desktop["runner"],vectors=vectors)


def verify(core,stage):
    name="arm64-v8a-"+core.game+"-vu"
    actual=json.loads((stage/(name+".json")).read_text())
    directory=(core.output/actual["desktop"]).resolve(strict=True)
    _,expected=build(core,directory,stage)
    expected["archive"]=file_hash(stage/(name+".a"))
    if actual!=expected: raise ValueError("Different VU archive or desktop reference")
    return actual


def stamp(game,source,tmp):
    core=select(game,*installed(game))
    source=source.resolve(strict=True)
    path=source.parent
    if path.name=="inputs": path=path.parent
    inputs,data=build(core,path,Path.cwd())
    if source!=inputs/"vu1" or vector_table(inputs,tmp)!=data["vectors"]:
        raise ValueError("Windows and ARM64 VU sources or registration differ")
    data["archive"]=file_hash(tmp/"mobile.a")
    (tmp/"mobile.json").write_text(json.dumps(data,indent=2)+"\n")
    print(game,data["desktop"],"matched",len(data["vectors"]["recorded"]),"images,",
          len(data["vectors"]["sources"]),"units, archive",data["archive"])


if __name__=="__main__":
    stamp(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3]))
