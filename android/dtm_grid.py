"""Boot the PAL disc through the 16-lap menu and save a separate private grid checkpoint."""
import argparse
import json
import os
import shutil
import subprocess

import dtm_host as dtm
from pilot_manifest import file_hash
from rig_report import check_pad,save_audit
from toca_distance import sources


SHOTS=(6438,6740,8000,8200)
MENU="9f4c18c0dbb061daa292a6798c4205057625dbfce1a87adf74e94104e9331d3a"
PICTURE="4b20311f44b6fc85fc9ca5f5b6ffcbf7dbc7734a73670e30861424efdc85852c"


def menu(tape):
    """Keep the original boot, car and start timings. Only edit the series-options screen."""
    rows=tape.splitlines(keepends=True)[:8200]
    if len(rows)!=8200: raise ValueError("short DTM input")
    for f in range(6290,6452):
        if rows[f-1]!=f"{f} 0 128 128 0 0\n".encode(): raise ValueError("occupied menu latch")
        # Down, thirteen distinct D-pad right presses, then back to Next.
        ly=255 if f<6302 else 0 if f>=6440 else 128
        mask=32 if 6310<=f<6440 and f%10<5 else 0
        rows[f-1]=f"{f} {mask} 128 {ly} 0 0\n".encode()
    return b"".join(rows)


def run(version,build,capture):
    binary=dtm.BUILD/f"dtm-grid-v{version}"
    folder=dtm.BUILD/(binary.name+"-16")
    if build:
        if binary.exists(): raise FileExistsError(binary)
        dtm.build(binary.name,grid=True,tile_worker=True)
    _,seed,_,_,_,hashes=sources("dtm",binary)
    qa=seed.parent/"distance-menu-v3"
    if file_hash(qa/"cmd.json")!=MENU or file_hash(qa/"frames/frame_06438.ppm")!=PICTURE:
        raise ValueError("different series-options reference")
    iso,=(dtm.SRC.parents[1]/"Disc-Images/toca-race-driver-2").glob("*.iso")
    tape=menu((dtm.STEERING/"rig-input.txt").read_bytes())
    command=[str(binary),str(iso),"0"]
    plan=dict(command=command,controls=hashes,menu=MENU,frame_6438=PICTURE,rtc=1700000000,limit=8200)
    if capture:
        folder.mkdir()
        save_audit(folder/"launch.json",plan)
        (folder/"rig-input.txt").write_bytes(tape)
        card=folder/"probe.ps2"
        shutil.copyfile(seed,card)
        if file_hash(card)!=file_hash(seed): raise ValueError("wrong QA seed")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(dtm.BUILD),MESA_SHADER_CACHE_DIR=str(dtm.BUILD),LP_NUM_THREADS="6")
        print(folder,"cold grid",flush=True)
        with (folder/"host.log").open("x") as log:
            subprocess.run(command,env=env,cwd=folder,stderr=log,stdout=subprocess.DEVNULL,check=True)
    if json.loads((folder/"launch.json").read_text())!=plan or (folder/"rig-input.txt").read_bytes()!=tape:
        raise ValueError("different launch or latch tape")
    log=(folder/"host.log").read_text(errors="replace")
    if ("llvmpipe" not in log or log.count("[state] saved frame 8000 ")!=1 or
            log.splitlines().count("[host-stop] frame limit reached")!=1 or "[state] loaded" in log):
        raise ValueError("missing cold checkpoint")
    rows=[line.split() for line in (folder/"rig-fields.txt").read_text().splitlines()]
    if [int(v[0]) for v in rows]!=list(range(1,8201)) or any(not 0<int(v[2])<=int(v[3]) for v in rows):
        raise ValueError("incomplete cold route")
    polls=[line.split() for line in (folder/"rig-polls.txt").read_text().splitlines()]
    inputs=[list(map(int,l.split()[1:])) for l in tape.splitlines()]
    menu_polls=[(int(f),int(t),bytes.fromhex(data)) for f,t,data in polls if 6180<=int(f)<=6460]
    for f,(index,t,packet) in zip(range(6180,6461),menu_polls,strict=True):
        if f!=index or not int(rows[f-1][1])<=t<int(rows[f][1]) or packet[:2]!=b"\xff\x79":
            raise ValueError(f"{f}: missing pressure-mode response")
        check_pad(packet,inputs[f-1])
    for f in SHOTS:
        magic,extent,maximum,raw=(folder/f"grid-{f}.ppm").read_bytes().split(b"\n",3)
        if (magic,extent,maximum,len(raw))!=(b"P6",b"511 511",b"255",511*511*3):
            raise ValueError(f"{f}: incomplete grid picture")
    files=["launch.json","rig-dtm-8000.state","rig-fields.txt","rig-polls.txt","rig-input.txt",
           "spu2.txt","host.log",*[f"grid-{f}.ppm" for f in SHOTS]]
    out=dict(artifacts={k:file_hash(folder/k) for k in files},menu_polls=len(menu_polls),polls=len(polls),
             checkpoint=rows[7999][4:10],finish=rows[-1][4:10])
    save_audit(folder/"grid-v1.json",out)
    print(folder,file_hash(folder/"grid-v1.json"),out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",type=int,default=1)
    p.add_argument("--build",action="store_true")
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    run(args.version,args.build,args.capture)
