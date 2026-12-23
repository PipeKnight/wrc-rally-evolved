"""Recheck the DTM raw-prefix substitution against the pre-existing RAW1 and mode 0 controls."""
import argparse
import os

import check_ordered_host as replay
from dtm_check import pictures
import dtm_host as host
from dtm_join import pinned
from dtm_turn import ORIGINAL
from gs_series import ordered_receipt,palette_coverage,raw_population,receipt
from ordered_clock_audit import raw_dispatch,verify
from pilot_manifest import file_hash
from rig_report import save_audit
import toca_raw
from toca_tiles import hashes,producer,read


ROOT=host.BUILD
PGS=ROOT/"raw-v21"


def proof(first=None):
    data=toca_raw.audit("dtm",first)
    stats=data["stats"]
    if any(stats[k]!=v for k,v in raw_population(first or "toca2").items()):
        raise ValueError("the identity proof covers a different set of draws")
    base=ROOT/("toca-raw-pgs-v1-8700" if first else "dtm-raw-v1-26")
    digest=("d65368689360d8489b51435649f1d5ebb179226ef34e7966576947bb9ca345b7" if first else
            "90f739a4f598cee0213dd0173767f33ba37b8230c0133dedc6c7a2f3ce1a5280")
    return base,pinned(base/"raw-identity-v1.json",digest),data


def placement():
    base,ref,_=proof()
    binary=pinned(ROOT/"dtm-raw-worker-v21","7a2293e02881521c49ad0b46bf91b3c8f0be10c9b24c83a19d3eca62cca9bfcb")
    expected=[(*h[:5],int(h[4]>=16)) for h,*_ in toca_raw.rows(base/"raster.log.gz")]
    return worker_capture(binary,base,ref,62,"raw",expected,1395,12)


def check_workers(text,expected,worker,inline):
    actual=[tuple(map(int,s.split())) for s in text.splitlines()]
    if (actual!=expected or len(actual)!=worker+inline or sum(r[5] for r in actual)!=worker or
            len({r[:3] for r in actual})!=len(actual)):
        raise ValueError("missing, reordered or misplaced DTM substitution")


def worker_capture(binary,base,ref,mode,tag,expected,worker,inline):
    work=ROOT/f"{binary.name}-{mode}"
    check_workers((work/"raster.log").read_text(),expected,worker,inline)
    info=producer("dtm",work,mode)
    if any(file_hash(base/name)!=file_hash(work/name) for name in ("spu2.txt","rig-gif.bin")):
        raise ValueError("changed worker payload")
    files=[ref,binary,*(work/name for name in (*host.RAW,"rig-gif.bin"))]
    save_audit(binary.with_suffix(".json"),dict(hashes=hashes(files),coverage=info,worker=worker,inline=inline))
    print("worker",worker,"inline",inline,info[tag])
    return info


def steering():
    expected=placement()
    binary=pinned(ROOT/"dtm-real-v21","3a071ccc026abfce0718a6ca585b8dc97a7c5e9e64db0340f22dd308a687dd4b")
    render_capture(binary,ROOT/"dtm-raw-worker-v21.json",62,expected)


def render_capture(binary,workers,candidate,expected):
    prior=pinned(ROOT/"dtm-real-v7.json","9feaf9c5be06319330428d8afebb4955e0d4c6720f0aa4b36c270c04480ee98a")
    runs=read(prior)["runs"]
    files=[prior,binary,workers]
    coverage={}
    for mode in (26,candidate):
        work=ROOT/f"{binary.name}-{mode}"
        info=producer("dtm",work,mode)
        frames,closing=pictures(work/"pictures.txt")
        if (info!=(runs["26"]["coverage"] if mode==26 else expected) or
                len(frames)!=runs["0"]["pictures"] or closing!=runs["0"]["closing"] or
                any(file_hash(work/name)!=runs["0"]["hashes"][name] for name in ("spu2.txt","pictures.txt"))):
            raise ValueError("different Hockenheim steering, GS/GIF, or audio output")
        coverage[mode]=info
        files.extend(work/name for name in (*runs["0"]["hashes"],"rig-gif.bin"))
        print(mode,len(frames),closing)
    palette_coverage(coverage)
    save_audit(binary.with_suffix(".json"),dict(hashes=hashes(files),coverage=coverage,pictures=len(frames),closing=closing))


def pgs():
    _,ref,data=proof(8700)
    binary=pinned(PGS/"replay","5e33cd8bce301a1249c58155605a0282891ae02359154f710f464e97a8e8affb")
    replay_capture(binary,ref,data,62,21,"raw","fallback",raw_population,raw_dispatch)


def replay_capture(binary,ref,data,candidate,suite,tag,baseline,population,dispatch):
    folder=binary.parent
    prior=pinned(ROOT/"tiles-v15/8700-0.txt","df2e096923e8fcf0e60460bc9a6f3fa266d62e75c5654e771d45c7f86e0b03ed")
    files=[binary,ref,prior]
    micro={}
    for mode in (0,4,26,candidate):
        path=folder/f"0-{mode}.txt"
        files.append(path)
        text=path.read_text()
        if "llvmpipe" not in text or "[micro-error]" in text:
            raise ValueError("invalid micro fixture")
        micro[mode]=ordered_receipt(text,mode,suite=suite)
    palette_coverage(micro)
    expected=receipt((ORIGINAL/"runtime-waits.txt").read_text(),"record")
    def oracle(text):
        return [s for s in text.splitlines() if s.startswith("[host-control] ")]
    images=oracle(prior.read_text())
    coverage={}
    clocks={}
    for mode in (0,26,candidate):
        path=folder/f"8700-{mode}.txt"
        log=path.read_text()
        journal=replay.clock_file(binary,ORIGINAL,mode,8700,8700)
        files.extend((path,journal))
        if (len(images)!=105 or not images[-1].startswith("[host-control] /gs-end.bin ") or
                oracle(log)!=images or "llvmpipe" not in log or receipt(log,"verify")!=expected):
            raise ValueError("different DTM PGS1 pictures, closing state or commands")
        coverage[mode]=ordered_receipt(log,mode)
        clocks[mode]=verify(journal.read_bytes(),log,coverage[mode],8700,mode,period=1)
        if clocks[mode]["version"]!=suite: raise ValueError(f"expected v{suite} clocks")
    palette_coverage(coverage)
    if coverage[candidate][tag]!=population(8700): raise ValueError("wrong DTM replay population")
    summary=dispatch(clocks,8700)
    draws=[r for r in clocks[candidate]["draws"] if r["path"]==tag]
    for draw,phone in zip(draws,data["adreno"]["matched"],strict=True):
        if phone["path"]!=baseline or draw!=dict(phone,path=tag,key=2,ticks=draw["ticks"]):
            raise ValueError("different draw from the original Adreno control")
    save_audit(folder/f"replay-v{suite}.json",dict(hashes=hashes(files),coverage=coverage,micro=micro,
                                         summary=expected,descriptors={m:r["descriptors"] for m,r in clocks.items()}))
    print("verified",expected["pictures"],"pictures and closing state",summary["matched"][f"{baseline} -> {tag}"]["prims"])


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    checks=dict(pgs=pgs,placement=placement,steering=steering)
    cli.add_argument("check",choices=checks)
    os.umask(0o077)
    checks[cli.parse_args().check]()
