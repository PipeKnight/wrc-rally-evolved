"""Exercise RGB boundaries, integrity and the archived/native replay distinction."""
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile
import zlib

import android_rgb as rgb
from gs_series import ordered_receipt,palette_coverage
from ordered_series import driver_info


class AndroidColor(unittest.TestCase):
    def test_rgb_micro_and_stream_must_share_one_driver(self):
        micro=b"[column-rgb-v2] pixels="
        stream=b"[gs-rgb-v2] field="
        suite=b"[ordered-suite] version=19\0[column-tie] pixels="
        with tempfile.TemporaryDirectory() as tmp:
            apk=Path(tmp)/"trial.apk"
            def identify(native):
                with zipfile.ZipFile(apk,"w") as z:
                    z.writestr("lib/arm64-v8a/libpilot.so",native)
                return driver_info(apk)
            self.assertEqual(identify(suite),(19,False))
            self.assertEqual(identify(suite+stream+micro),(19,True))
            for bad in (suite+stream,suite+micro,stream+micro,suite+stream+micro+b"[gs-rgb] limit=",
                        suite.replace(b"19",b"18")+stream+micro):
                with self.assertRaises(ValueError): identify(bad)

    def test_column_differential_only_in_the_micro_suite(self):
        exact="""[ordered] mode=0 calls=1 accepted=0 format=1 partial=0 unsupported=0 forced=0 kicks=1 culled=1 sent=0 vertices=3 adc=0
[ordered-device] timestamp=1
"""
        tag="[column-rgb-v2] pixels=2294 outside=2293 max=255\n"
        self.assertNotIn("column_rgb",ordered_receipt(exact,0))
        with self.assertRaises(ValueError): ordered_receipt(exact+tag,0)
        trial=exact+"""[micro] cases=43 comparisons=4 words=1048576 invalid=0
[ordered-suite] version=19
[lod-test] samples=512 passed=342 switches=5 comparisons=2 words=1048576 specialized=0 invalid=0
[mixed-test] cases=50 comparisons=1 words=1048576 base=0 indexed=0 solid=0 invalid=0
[sprite16-test] samples=24576 comparisons=6 words=1048576 specialized=0 invalid=0
[upload-test] records=13 comparisons=2 words=1048576 wraps=1 partial=1 joined=0 invalid=0
[feedback-test] samples=32768 comparisons=4 words=1048576 promoted=0 invalid=0
[prefix-test] samples=16640 comparisons=2 words=1048576 sprites=0 invalid=0
[tour-test] samples=257 comparisons=3 words=1048576 selected=0 invalid=0
[sweep-test] samples=221184 comparisons=3 words=1048576 pages=0 invalid=0
[column-tie] pixels=229376 words=1048576 red=122 invalid=0
[columns-test] samples=917504 comparisons=4 words=1048576 selected=0 invalid=0
[lanes-test] samples=921600 comparisons=6 words=1048576 selected=0 invalid=0
[inset-test] samples=131072 comparisons=8 words=1048576 selected=0 invalid=0
[overlay-test] samples=983280 comparisons=4 words=1048576 selected=0 invalid=0
[tile-test] worker_selected=0 invalid=0
"""
        self.assertEqual(ordered_receipt(trial+tag,0,suite=19)["column_rgb"]["outside"],2293)
        for bad in (tag+tag,tag.replace("2293","2294"),tag.replace("255","19"),tag.replace("2294","2292"),
                    tag.replace("max=","max=9 max="),tag.replace("-v2","-v3")):
            with self.assertRaises(ValueError): ordered_receipt(trial+bad,0,suite=19)

    def test_exactly_one_percent_is_allowed_per_image_not_per_run(self):
        self.assertEqual(rgb.allowance(640,448),2867)
        clean=bytes(300)
        def image(n): return rgb.measure(clean,b"\x14\xff\x14"*n+clean[3*n:],10,10)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            ref=path/"control"
            proof=path/f"{rgb.POLICY}-control.json"
            good={"1":image(1),"2":image(0)}
            self.assertTrue(rgb.record(path,ref,(10,10),good)["passed"])
            original=proof.read_bytes()
            with self.assertRaisesRegex(ValueError,"differs from saved evidence"):
                rgb.record(path,ref,(10,10),dict(good,**{"2":image(1)}))
            self.assertEqual(proof.read_bytes(),original)
            bad={"1":image(2),"2":image(0)}
            result=rgb.record(path,path/"second",(10,10),bad,require=False)
            self.assertEqual(result["failed"],{"1":2})
            with self.assertRaisesRegex(ValueError,"more than 1 pixels"):
                rgb.record(path,path/"second",(10,10),bad)

    def test_same_hash_still_requires_a_complete_png_and_matching_set(self):
        def chunk(name,data):
            return struct.pack(">I",len(data))+name+data+struct.pack(">I",zlib.crc32(name+data))
        png=(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",2,3,8,2,0,0,0))+
             chunk(b"IDAT",zlib.compress(bytes(21)))+chunk(b"IEND",b""))
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"source",Path(tmp)/"destination"
            a.mkdir()
            b.mkdir()
            name="test-10.png"
            bad_filter=png[:33]+chunk(b"IDAT",zlib.compress(bytes(14)+b"\x05"+bytes(6)))+png[-12:]
            for value in (png[:-12],png[:-1]+b"\0",png+b"x",bad_filter,png):
                for d in (a,b): (d/name).write_bytes(value)
                if value!=png:
                    with self.assertRaises(ValueError): rgb.compare_pngs(a,b,[name],(2,3))
            with self.assertRaises(ValueError): rgb.compare_pngs(a,b,[name],(3,2))
            self.assertTrue(rgb.compare_pngs(a,b,[name],(2,3))["passed"])
            for names in ([],[name,name],[name,"test-11.png"]):
                with self.assertRaises(ValueError): rgb.compare_pngs(a,b,names,(2,3))
            (b/"test-11.png").write_bytes(png)
            with self.assertRaises(ValueError): rgb.compare_pngs(a,b,[name],(2,3))
            self.assertTrue(rgb.compare_pngs(a,b,[name],(2,3),subset=True)["passed"])

    def test_v2_counts_each_ct32_plane_and_rejects_misplaced_journals(self):
        rows=[f"[gs-rgb-v2] field={f} page={i} pixels=0 outside=0 max=0"
              for f in range(5477,5581) for i in [0,1]]
        rows[0]="[gs-rgb-v2] field=5477 page=0 pixels=2294 outside=2293 max=255"
        with tempfile.TemporaryDirectory() as tmp:
            apk=Path(tmp)/"ordered.apk"
            with zipfile.ZipFile(apk,"w") as z:
                z.writestr("lib/arm64-v8a/libpilot.so",b"[gs-rgb-v2] field=")
            log="\n".join(rows)
            report=rgb.ordered_report(apk,log,5480,50)
            self.assertEqual(report["changed"],{"5477:0":dict(different=2294,outside=2293,maximum=255)})
            for invalid in (log.replace("2293","2294"),log.replace("max=255","max=19"),
                            log.replace("page=1","page=0"),log.replace("5477","5476"),
                            "\n".join(rows[:-1]),log+"\n"+rows[-1]):
                with self.assertRaises(ValueError): rgb.ordered_report(apk,invalid,5480,50)
            for mode in (0,4):
                with self.assertRaises(ValueError): rgb.ordered_report(apk,log,5480,mode)
            with self.assertRaises(ValueError): rgb.ordered_report(apk,log,5800,50)

    def test_rounding_tie_does_not_exempt_other_micro_counters(self):
        control=dict(counters=dict(mode=15),columns={},ring={},upload={},columns_test=dict(selected=0),
                     column_tie=dict(pixels=229376,red=122),column_rgb=dict(pixels=0,outside=0,max=0))
        arm=dict(control,counters=dict(mode=50),columns=dict(batches=3),columns_test=dict(selected=3),
                 column_tie=dict(pixels=229376,red=123),column_rgb=dict(pixels=1,outside=0,max=1))
        palette_coverage({15:control,50:arm})
        for change in (dict(red=121),dict(red=124),dict(pixels=229375)):
            with self.assertRaises(ValueError):
                palette_coverage({15:control,50:dict(arm,column_tie=dict(arm["column_tie"],**change))})

    def test_rounding_and_isolated_outliers(self):
        # A one-level red tie followed by two opposite 19-level changes,
        # then a single pixel over the limit in more than one channel.
        original=bytes.fromhex("7aabdc 00ff80 ff00ff 010203")
        candidate=bytes.fromhex("7babdc 13ec80 ec13ec 1516ff")
        stats=rgb.measure(original,candidate,2,2)
        self.assertEqual((stats["different"],stats["outside"],stats["maximum"]),(4,1,252))
        self.assertEqual(stats["first"]["expected"],"7aabdc")
        self.assertEqual((stats["first_outside"]["x"],stats["first_outside"]["y"]),(1,1))
        self.assertEqual(rgb.measure(original[:9],candidate[:9],3,1)["outside"],0)
        for i in range(3):
            small=bytearray(3)
            small[i]=20
            for a,b in [(small,bytes(3)),(bytes(3),small)]:
                self.assertEqual(rgb.measure(a,b,1,1)["outside"],1)
        with self.assertRaises(ValueError): rgb.measure(original,original[:-3],2,2)

    def test_receipt_requires_complete_typed_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk=Path(tmp)/"ordered.apk"
            for enabled in (False,True):
                with zipfile.ZipFile(apk,"w") as z:
                    z.writestr("lib/arm64-v8a/libpilot.so",b"[gs-rgb] limit=" if enabled else b"old")
                def check(s,first=5480,mode=50):
                    return rgb.ordered_report(apk,s,first,mode)
                tag="[gs-rgb] limit=20 fields=1 pixels=2 max=1"
                if not enabled:
                    self.assertIsNone(check(""))
                    with self.assertRaises(ValueError): check(tag)
                    continue
                self.assertEqual(check(tag)["maximum"],1)
                self.assertEqual(check(tag.replace("max=1","max=19"))["maximum"],19)
                for bad in ("",tag+"\n"+tag,tag.replace("max=1","max=20"),tag.replace("limit=20","limit=21"),
                            tag.replace("fields=1","fields=0"),tag.replace("pixels=2","pixels=458753")):
                    with self.assertRaises(ValueError): check(bad)
                with self.assertRaises(ValueError): check(tag,mode=0)
                with self.assertRaises(ValueError): check(tag,first=10800)
