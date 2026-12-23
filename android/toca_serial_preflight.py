"""Exercise a short serial APK's real launch plan locally, stopping before Android instrumentation."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import motegi_device
import pilot_manifest
import run_pilot as pilot
from sound_audit import MINUTE_TAPES,SERIAL,SELECTOR
from sound_series import archive,command,inputs,trial_command
from toca_minute import Minute,trials


class Checked(Exception):
    pass


def check(stage,game,variant,*,entry=False):
    root=pilot.HERE.parents[1]/pilot.REPOS[game]/"local/android"
    digest=SERIAL[variant][game]
    selector=SELECTOR[variant]
    apk=archive(root,game,digest,minute=True)
    minute=Minute(game,stage)
    mode,reference,live,_=inputs(root,game,digest)
    native=pilot_manifest.build_inputs(apk,game,stage,joint_vu=game=="toca3")
    _,_,last,_=minute.window
    expected_route=dict(live["route"],limit=last,**{"rig-input.txt":MINUTE_TAPES[game]})
    checkpoint=live["inputs"]["initial_state_sha256"]
    if (native["staged_archives_sha256"]!=live["inputs"]["staged_archives_sha256"] or
            minute.matched["coverage"]["counters"]["mode"]!=mode):
        raise ValueError("different native control")
    opts=SimpleNamespace(adb="mock",port="5038",game=game,stage=stage,archive=digest)
    plan=trials(None,False,False,False,True,qualified=entry)
    if len(plan)!=(6 if entry else 17): raise ValueError("incomplete serial plan")
    if entry and [(p,c,fast) for p,c,_,_,fast in plan]!=[
            ("oracle",2,False),("verify",3,True),("profile",3,True),*([("clean",3,True)]*3)]:
        raise ValueError("wrong serial entry order")
    temp=stage/"ordered-host"
    if not all(p.resolve(strict=True).is_relative_to(Path.home()) for p in (temp,stage,apk,minute.tape,pilot.HERE)):
        raise ValueError("use the native Linux stage")
    for i,(phase,cell,worker,core,enabled) in enumerate([plan[0],*plan]):
        path=0 if phase=="oracle" else mode
        args=command(opts,reference,path,phase,cell)
        args[args.index("--inputs")+1]=str(minute.tape)
        args+=["--toca-"+selector,str(int(enabled)),"--toca-minute"]
        if not i: args+=["--toca-lost"]
        if worker or core is not None: raise ValueError("non-serial arm")
        remote={"/data/app/mock/base.apk":digest}
        def fake(cmd,**kwargs):
            if cmd[:4]!=["mock","-P","5038","-d"]: raise ValueError("unexpected subprocess")
            call=cmd[4:]
            if call[:3]==["shell","pm","path"]: return "package:/data/app/mock/base.apk"
            if call[:2]==["shell","test"]: return ""
            if call[0]=="push":
                remote[call[2]]=pilot_manifest.file_hash(Path(call[1]))
                return ""
            if call[:2]==["shell","sha256sum"]:
                state="rig-osc-5100.state" if game=="toca3" else "rig-dtm-8000.state"
                return checkpoint if call[2].endswith("/"+state) else remote[call[2]]
            raise ValueError(call)
        def observe(adb,cli,cmd,out,manifest):
            token=cmd[cmd.index("motegiLaunch")+1]
            expected=trial_command(live,last,path,phase in ("oracle","verify"),cell,phase=="profile",token,
                                   **{selector:enabled})
            if not i:
                j=expected.index("motegiLaunch")+2
                expected[j:j]=["-e","tocaLost","1"]
            if (cmd!=expected or manifest!=json.loads((out/"run.json").read_bytes()) or
                    manifest["route"]!=expected_route or manifest["command"]!=cmd or
                    manifest["inputs"]!=dict(native,initial_state_sha256=checkpoint) or
                    manifest["apk"]!=digest or manifest["audio"]!=(cell==3) or
                    manifest.get("joint_vu",False)!=(game=="toca3")):
                raise ValueError(f"{game} {variant} trial {i}: unmatched launch")
            raise Checked
        with TemporaryDirectory(dir=temp) as tmp,patch.object(sys,"argv",args[2:]), \
                patch.object(pilot.sp,"check_output",fake), \
                patch.object(pilot.time,"strftime",return_value=str(Path(tmp)/"run")), \
                patch.object(pilot_manifest,"device",return_value=live["before"]), \
                patch.object(motegi_device,"preflight",lambda adb,out:(out/"preflight.txt").touch()), \
                patch.object(motegi_device,"measure",observe),redirect_stdout(StringIO()):
            try: pilot.main()
            except Checked: continue
            raise ValueError("missing launch")
    print(game,variant,mode,digest,len(plan)+1,"commands checked")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("variant",choices=SERIAL)
    p.add_argument("--entry",choices=MINUTE_TAPES,help="Check entry commands only; live use still requires promotion")
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    if args.entry and args.entry not in SERIAL[args.variant]: p.error("missing serial APK")
    for game in ([args.entry] if args.entry else SERIAL[args.variant]):
        check(args.stage,game,args.variant,entry=bool(args.entry))
