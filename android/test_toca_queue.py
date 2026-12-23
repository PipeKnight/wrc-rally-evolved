"""Verify that retries cannot append to a partial series or reuse a previous runner."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pilot_manifest import file_hash
import toca_queue as queue
import toca_resources


class PhonePlans(unittest.TestCase):
    def test_promoted_entry_keeps_the_comparison_separate(self):
        import run_pilot
        from toca_review import locate
        from datetime import datetime
        with TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            root=base/run_pilot.REPOS["toca2"]/"local/android"
            source=root/"toca-normal-20261223-080301"
            source.mkdir(parents=True)
            decision=source/"normal-decision-v1.json"
            decision.write_bytes(b'{"promote":true}')
            sha=file_hash(decision)
            digest=hashlib.sha256(b"candidate").hexdigest()
            archive=root/"private-controls"/digest[:12]
            archive.mkdir(parents=True)
            (archive/"toca2-ordered.apk").write_bytes(b"candidate")
            (archive/"normal-1.log").write_text("comparison")
            stock=root/"toca2-vk-arm64.apk"
            stock.write_bytes(b"original")
            restored="toca2 installed APK and original icon verified "+file_hash(stock)
            def choose(): return queue.next_log(root,"toca2","entrynormal",None)
            with patch.object(queue,"ENTRIES",{("toca2","entrynormal"):("normal",source.name,sha)}), \
                    patch.object(queue,"builds",return_value={"entrynormal":{"toca2":digest}}), \
                    patch.object(run_pilot,"HERE",base/"pilot/android"):
                decision.write_bytes(b'{"promote":true} ')
                with self.assertRaises(ValueError): choose()
                decision.write_bytes(b'{"promote":true}')
                log=choose()
                self.assertEqual(queue.selection(root,"toca2","entrynormal"),["--serial-from",str(source)])
                self.assertEqual(log.name,"entrynormal-1.log")
                folder=root/"toca-entry-normal-20261223-120001"
                folder.mkdir()
                with self.assertRaises(RuntimeError): choose()
                stamp=datetime(2026,12,23,12,0,1).astimezone().isoformat()
                start=dict(task="toca2:entrynormal",time=stamp,retry=None)
                end=dict(time=stamp,code=0)
                log.write_text(f"{source} {{'promote': True}}\n{folder}\n{restored}\n{restored}\n"
                               f"run-20261223-120015 oracle 95 None\n{restored}\n{folder} {{'passed': False}}\n")
                proof=dict(producer="normal",name=source.name,decision=sha)
                state=dict(game="toca2",apk=digest,entry="normal",qualification=proof,
                           runs=["run-20261223-120015"],complete=True)
                path=folder/"series.json"
                path.write_text(json.dumps(state))
                self.assertEqual(locate(start,end)[:3],(folder,"entrynormal",False))
                proof["decision"]="a"*64
                path.write_text(json.dumps(state))
                with self.assertRaises(ValueError): locate(start,end)

    def test_only_one_reviewed_failure_per_retry(self):
        digest=hashlib.sha256(b"experiment").hexdigest()
        with TemporaryDirectory() as tmp,patch.object(queue,"builds",return_value={"group":{"toca2":digest}}):
            root=Path(tmp)
            apk=root/"private-controls"/digest[:12]/"toca2-ordered.apk"
            apk.parent.mkdir(parents=True)
            apk.write_bytes(b"experiment")
            stock=root/"toca2-vk-arm64.apk"
            stock.write_bytes(b"original")
            def choose(retry=None): return queue.next_log(root,"toca2","group",retry)
            log=choose()
            self.assertEqual(log.name,"group-1.log")
            log.write_bytes(b"restored")
            folder=root/"toca-group-20261223-000001"
            folder.mkdir()
            series=folder/"series.json"
            series.write_text(json.dumps(dict(game="toca2",apk=digest,complete=False)))
            proof=folder/"rejected-runner-v1.json"
            proof.write_text(json.dumps(dict(game="toca2",accepted=False,series=file_hash(series),
                                             restoration=file_hash(log),stock=file_hash(stock))))
            retry=file_hash(proof)
            self.assertEqual(choose(retry),log.with_name("group-2.log"))
            with self.assertRaises(RuntimeError): choose()
            with self.assertRaises(ValueError): choose("0"*64)
            for path in (proof,series,log,stock,apk):
                initial=path.read_bytes()
                path.write_bytes(initial+b" ")
                with self.subTest(path=path),self.assertRaises(ValueError): choose(retry)
                path.write_bytes(initial)
            for extra in (folder/"audit-v1.json",folder/"group-decision-v1.json",
                          folder/"rejected-focus-v1.json",log.with_name("group-2.log")):
                extra.touch()
                with self.subTest(extra=extra),self.assertRaises(ValueError): choose(retry)
                extra.unlink()
            (root/"toca-group-20261223-000002").mkdir()
            with self.assertRaises(ValueError): choose(retry)

    def test_separate_recovery_requires_both_logs(self):
        digest=hashlib.sha256(b"test").hexdigest()
        with TemporaryDirectory() as tmp,patch.object(queue,"builds",return_value={"hint":{"toca3":digest}}):
            root=Path(tmp)
            archive=root/"private-controls"/digest[:12]
            archive.mkdir(parents=True)
            (archive/"toca3-ordered.apk").write_bytes(b"test")
            stock=root/"toca3-vk-arm64.apk"
            stock.write_bytes(b"stock")
            log=archive/"hint-1.log"
            log.write_bytes(b"install failed")
            folder=root/"toca-hint-20261223-072016"
            folder.mkdir()
            recovery=folder/"recovery-v1.log"
            recovery.write_bytes(b"installed")
            state=folder/"series.json"
            state.write_text(json.dumps(dict(game="toca3",apk=digest,complete=False)))
            proof=folder/"rejected-memory-v1.json"
            proof.write_text(json.dumps(dict(game="toca3",series=file_hash(state),accepted=False,
                        runner=file_hash(log),restoration=file_hash(recovery),stock=file_hash(stock))))
            def choose(): return queue.next_log(root,"toca3","hint",file_hash(proof))
            self.assertEqual(choose(),archive/"hint-2.log")
            for path in (log,recovery):
                initial=path.read_bytes()
                path.write_bytes(initial+b"!")
                with self.assertRaises(ValueError): choose()
                path.write_bytes(initial)

    def test_wait_only_before_fresh_conditioning(self):
        ready=dict(commit_mib=8192,physical_mib=2048)
        low=dict(ready,physical_mib=2047)
        with patch.object(toca_resources.time,"sleep") as pause:
            with patch.object(toca_resources,"available",side_effect=[low,dict(ready,commit_mib=8191),ready,low]):
                self.assertEqual(toca_resources.before_conditioning(),ready)
                self.assertEqual(pause.call_count,2)
                with self.assertRaises(RuntimeError): toca_resources.guard()
                self.assertEqual(pause.call_count,2)
            with patch.object(toca_resources,"available",return_value=low):
                with self.assertRaises(RuntimeError): toca_resources.before_conditioning()
                self.assertEqual(pause.call_count,62)

    def test_journal_and_low_commit_stop_before_next_child(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"batch.jsonl"
            args=SimpleNamespace(tasks=["toca2:normal","toca3:group"],leased_task=False,retry=None,
                                 port="5038",adb="test adb",stage=Path(tmp),journal=path,
                                 reviewed=[("toca3:group","a"*64)])
            ready=dict(commit_mib=8192,physical_mib=2048)
            with patch.object(queue.subprocess,"run",return_value=SimpleNamespace(returncode=0)) as run:
                for low in (dict(ready,commit_mib=8191),dict(ready,physical_mib=2047)):
                    with patch.object(toca_resources,"available",side_effect=[ready,low]):
                        with self.assertRaisesRegex(RuntimeError,"host memory"): queue.run(args)
                    self.assertEqual(run.call_count,1)
                    self.assertNotIn("--retry",run.call_args.args[0])
                    self.assertEqual([json.loads(s)["event"] for s in path.read_text().splitlines()],["start","exit","error"])
                    with self.assertRaises(FileExistsError): queue.run(args)
                    path.unlink()
                    run.reset_mock()
                args.wait_memory=True
                with patch.object(toca_resources,"available",side_effect=[ready,low,ready]), \
                        patch.object(toca_resources.time,"sleep") as pause:
                    queue.run(args)
                    pause.assert_called_once_with(5)
                rows=[json.loads(s) for s in path.read_text().splitlines()]
                self.assertEqual([r["event"] for r in rows],["start","exit","start","exit"])
                self.assertEqual(rows[2]["memory"],ready)
                self.assertEqual(run.call_args.args[0][-2:],["--retry","a"*64])
                for bad in ([("toca2:hint","b"*64)],args.reviewed*2):
                    args.reviewed=bad
                    with self.assertRaises(ValueError): queue.batch(args,None)
                self.assertEqual(run.call_count,2)

    @patch.object(toca_resources,"available",return_value=dict(commit_mib=8192,physical_mib=2048))
    def test_separate_interpreters_and_failed_child(self,_available):
        args=SimpleNamespace(tasks=["toca2:hint","toca3:hint"],leased_task=False,retry=None,
                             port="5038",adb="test adb",stage=Path("native stage"))
        with patch.object(queue.subprocess,"run",side_effect=[SimpleNamespace(returncode=n) for n in (1,0,0)]) as run:
            with self.assertRaisesRegex(RuntimeError,"toca2:hint"): queue.run(args)
            for call,task in zip(run.call_args_list,args.tasks,strict=True):
                self.assertEqual(call.args[0],[sys.executable,"-B","-u",queue.__file__,task,"--leased-task",
                                  "--stage",str(args.stage),"--port","5038","--adb",args.adb])
            args.retry="a"*64
            with self.assertRaises(ValueError): queue.run(args)
            args.tasks=args.tasks[:1]
            queue.run(args)
            self.assertEqual(run.call_args.args[0][-2:],["--retry",args.retry])
            args.retry=None
            args.tasks*=2
            with self.assertRaises(ValueError): queue.run(args)
            self.assertEqual(run.call_count,3)

    def test_child_does_not_import_experiment_before_lease(self):
        # Exercise the actual CLI with an inert context manager and a fresh module cache.
        code="""
import contextlib,runpy,sys,device_slot
@contextlib.contextmanager
def lease():
    if set(sys.modules).intersection(('run_pilot','toca_minute','sound_audit','toca_split')):
        raise RuntimeError('runner loaded before lease')
    print('lease')
    raise SystemExit(0)
    yield
device_slot.phone=lease
sys.argv=['toca_queue.py','toca2:hint','--leased-task','--stage','unused']
runpy.run_module('toca_queue',run_name='__main__')
"""
        output=subprocess.check_output([sys.executable,"-B","-c",code],cwd=Path(queue.__file__).parent,
                                       text=True,timeout=20)
        self.assertEqual(output.strip(),"lease")
