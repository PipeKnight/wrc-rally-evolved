import contextlib
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import device_slot
import wrc_views


class LeaseTests(unittest.TestCase):
    def test_only_owning_thread_can_nest_and_exceptions_release(self):
        connect=sqlite3.connect
        with tempfile.TemporaryDirectory() as tmp, patch.object(device_slot,"__file__",str(Path(tmp)/"android/device_slot.py")), \
                patch.object(sqlite3,"connect",side_effect=lambda path,timeout:connect(path,timeout=0)):
            @device_slot.phone()
            def screen(fail=False):
                with device_slot.phone():
                    if fail: raise RuntimeError("interrupted")

            with ThreadPoolExecutor(max_workers=1) as other:
                with self.assertRaisesRegex(RuntimeError,"interrupted"),device_slot.phone():
                    screen()
                    with self.assertRaisesRegex(sqlite3.OperationalError,"locked"):
                        other.submit(screen).result()
                    screen(True)
                other.submit(screen).result()


class CameraResumeTests(unittest.TestCase):
    def test_reuse_only_the_correct_verified_camera(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            root=Path(tmp)
            source=root/"ss1-views-20261221-103448"
            source.mkdir()
            first=root/"reference"
            state=dict(archive="producer",classes="frozen",markers="arm",plan="plan",drive="drive",views=[])
            meta=dict(stream={"gs-"+k+".bin":k for k in ("begin","end","pictures","packets")})
            folder="remote/"+wrc_views.directory(0)
            summary=dict(first=14800)
            capture="run-20261221-103448"
            entry=dict(reference=first.name,capture=capture,verified="gs-verify-20261221-103631",
                       marks="wrc-marks-20261221-103708",directory=wrc_views.directory(0),summary=summary,
                       gif="gif",signature="geometry")
            marks=dict(complete=True,capture=capture,trace=capture,frozen_from="frozen",apk="arm",signature="geometry")
            (root/entry["marks"]).mkdir()
            stack.enter_context(patch("wrc_pass_run.reference",return_value=(meta,summary,folder)))
            replay=stack.enter_context(patch("gs_screen_audit.replay"))
            stack.enter_context(patch("wrc_views.inspect",return_value=dict(moving_turn=True)))
            stack.enter_context(patch("wrc_views.verify",return_value=dict(gif_sha256="gif")))
            stack.enter_context(patch("wrc_lineage.audit",return_value=dict(semantic_sha256="geometry")))
            def check(view=entry,marker=marks,changed="",**kwargs):
                data=dict(state,views=[view])
                data.update(kwargs)
                (source/"series.json").write_text(json.dumps(data))
                (root/entry["marks"]/"series.json").write_text(json.dumps(marker))
                def adb(cmd,op,name):
                    self.assertEqual((cmd,op),("shell","sha256sum"))
                    self.assertTrue(name.startswith(folder))
                    return "different" if name.endswith(changed) and changed else meta["stream"][name[len(folder):]]
                return wrc_views.validated_first(source,state,adb,root/"floor",first)
            self.assertEqual(check(),entry)
            replay.assert_called_once_with(root/entry["verified"],root/capture,meta,summary,"producer","verify",3)
            for change in (dict(archive="wrong"),dict(plan="changed"),dict(complete=True),dict(views=[]),
                           dict(view=dict(entry,directory=wrc_views.directory(1))),dict(view=dict(entry,gif="bad")),
                           dict(view=dict(entry,signature="bad")),dict(view=dict(entry,capture="../"+capture)),
                           dict(marker=dict(marks,complete=False)),dict(marker=dict(marks,frozen_from="other")),
                           dict(changed="gs-pictures.bin")):
                with self.subTest(change=change),self.assertRaises(ValueError): check(**change)
