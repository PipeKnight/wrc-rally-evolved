"""Verify the locally signed APK and original Developer Hub artwork on the target USB phone."""
import argparse
from pathlib import Path
import re
import subprocess as sp
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from run_pilot import REPOS,HERE
from pilot_manifest import file_hash
from tokyo import REPOS as TOKYO

def check(adb,game,install,mesh_play=False):
    root=HERE.parents[1]/REPOS[game]/"local/android"
    if mesh_play and game!="wrc": raise ValueError("No mesh pilot for this game")
    apk=root/(game+("-tokyo.apk" if game in TOKYO else "-mesh-play.apk" if mesh_play else "-vk-arm64.apk"))
    png=(root/"launcher-icon.png").read_bytes()
    with zipfile.ZipFile(apk) as z:
        names=[p for p in z.namelist() if p.startswith("res/mipmap") and p.endswith("/pilot_icon.png")]
        if len(names)!=1 or z.read(names[0])!=png: raise ValueError(f"{game}: wrong launcher icon")
    if install and "Success" not in adb("install","-r",apk): raise RuntimeError(f"{game}: installation failed")
    package="org.pipeknight."+game+".pilot"
    path=adb("shell","pm","path",package).removeprefix("package:")
    if not re.fullmatch(r"/data/app/[a-zA-Z0-9_=.~+/\-]+/base\.apk",path): raise ValueError("unexpected apk path")
    digest=file_hash(apk)
    if digest!=adb("shell","sha256sum",path).split()[0]: raise ValueError(f"{game}: different APK installed")
    print(game,"installed APK and original icon verified",digest,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",nargs="+",choices=REPOS)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5037")
    parser.add_argument("--install",action="store_true")
    args=parser.parse_args()
    def adb(*cmd):
        return sp.check_output([args.adb,"-P",args.port,"-d",*map(str,cmd)],text=True,errors="replace",timeout=120).strip()
    for game in args.game: check(adb,game,args.install)
