"""Verify the cold matrix receipts independently of graphics and guest data."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ordered_live import condition_policy
from pilot_manifest import file_hash
import sega_screen
import sega_series
import wrc_series


class MatrixPower(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)/"matrix"
        self.folder.mkdir()
        self.before=dict(model="phone",android="15",build="test",low_power="0",thermal="0",
                         wakefulness="Awake",policy3_max_khz="2592000",policy7_max_khz="2227200",
                         battery_deci_c="362")

    def matrix(self,game):
        folder=self.folder
        samples={}
        state=dict(condition=condition_policy(cool_retry=True),samples=samples)
        head,live=("legacy","live-0") if game=="sega" else ("headless-00","live-00")
        order={head:"gs-verify-20261221-175013",live:"run-20261221-175045"}
        manifests=[]
        for i,(tag,name) in enumerate(order.items()):
            p=folder.parent/name
            p.mkdir()
            sensor=folder/(tag+".condition")
            sensor.write_text("2592000 2227200 362 3\n"+f"2592000 2227200 {361+i} 0\n"*3)
            m=dict(game=game,before=self.before,after=self.before)
            if not i: m["preflight"]=file_hash(sensor)
            (p/"run.json").write_text(json.dumps(m))
            samples[tag]=dict(name=name,manifest=file_hash(p/"run.json"),sensor=file_hash(sensor))
            manifests.append(m)
        state.update(headless=[dict(name=order[head])],live=[dict(name=order[live])])
        def verify():
            if game=="sega": return sega_series.power(folder,state,order)
            return wrc_series.power(folder,state,manifests)
        self.assertEqual(verify()["wakefulness"],"Awake")
        state["samples"]=dict(reversed(samples.items()))
        with self.assertRaises(ValueError): verify()
        state["samples"]=samples
        for key in ("sensor","manifest","name"):
            proof=samples[head]
            samples[head]=dict(proof,**{key:samples[live][key]})
            with self.assertRaises(ValueError): verify()
            samples[head]=proof
        for tag,path,changes in ((head,"preflight",["different",None]),(live,"game",["toca2"])):
            manifest=folder.parent/order[tag]/"run.json"
            original=manifest.read_bytes()
            for value in changes:
                m=json.loads(original)
                if value is None: m.pop(path)
                else: m[path]=value
                manifest.write_text(json.dumps(m))
                samples[tag]["manifest"]=file_hash(manifest)
                with self.assertRaises(ValueError): verify()
            manifest.write_bytes(original)
            samples[tag]["manifest"]=file_hash(manifest)
        sensor=folder/(live+".condition")
        original=sensor.read_bytes()
        sensor.unlink()
        with self.assertRaises(ValueError): verify()
        for suffix in (""," 3"):
            sensor.write_text(f"2592000 2227200 361{suffix}\n"*3)
            samples[live]["sensor"]=file_hash(sensor)
            with self.assertRaises(ValueError): verify()
        sensor.write_bytes(original)
        samples[live]["sensor"]=file_hash(sensor)
        self.assertEqual(verify()["thermal"],"0")
        manifest=folder.parent/order[live]/"run.json"
        for change in (dict(thermal="3"),dict(wakefulness="Dozing"),dict(policy7_max_khz="1843200")):
            manifest.write_text(json.dumps(dict(manifests[1],after=dict(self.before,**change))))
            samples[live]["manifest"]=file_hash(manifest)
            with self.assertRaises(ValueError): verify()

    def test_ss1_power(self):
        self.matrix("wrc")

    def test_sega_power(self):
        self.matrix("sega")

    def test_sega_prelaunch_has_no_instrumentation(self):
        name="run-20261221-175045"
        path=self.folder.parent/name
        path.mkdir()
        state=dict(runs=[],profiles=[],apk={"fifo":"a"*64})
        command="segaFifo 3 clean 1 segaEpoch 1700000000 waits 0 fastUntil 9400".split()
        manifest=dict(game="sega",variant="fifo",command=command,route_id=sega_screen.SEGA_FIXED,
                      apk=state["apk"]["fifo"],before=dict(self.before,thermal="3"))
        text=(f"sega {state['apk']['fifo']} {name}\n"
              'check_operating_range(dict(manifest,after=manifest["before"]))\n'
              "ValueError: TOCA operating range changed after conditioning\n")
        log=self.folder/"live-0.log"
        def rejected(): return sega_screen.reject(self.folder,state,{}, {})
        log.write_text(text)
        for changes in (dict(after=self.before),dict(before=self.before),dict(command=command+["clean","1"])):
            (path/"run.json").write_text(json.dumps(dict(manifest,**changes)))
            with self.assertRaises(ValueError): rejected()
        (path/"run.json").write_text(json.dumps(manifest))
        for bad in (text+text,text.splitlines()[0]+"\n","INSTRUMENTATION_CODE: 0\n"+text):
            log.write_text(bad)
            with self.assertRaises(ValueError): rejected()
        log.write_text(text)
        self.assertFalse(rejected()["accepted"])
        (path/"result.txt").touch()
        with self.assertRaises(ValueError): rejected()
