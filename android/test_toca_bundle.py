"""Verify the bundled decoder at DMA boundaries against the original state snapshots."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from profile_frontend import once
import toca_bundle as bundle


class Bundle(unittest.TestCase):
    def test_exact_arm_and_drain(self):
        from sound_series import trial_command
        import toca_bundle_device as device
        from toca_minute import trials
        import toca_split
        for game,mode,last in (("toca2",43,11700),("toca3",47,9000)):
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for other in (dict(worker=True),dict(core="7"),dict(unpack=False),dict(role=False),dict(leaf=True)):
                with self.assertRaises(ValueError): trial_command(live,last,mode,False,3,False,"x",bundle=True,**other)
            with self.assertRaises(ValueError): trial_command(live,last,0,True,2,False,"x",bundle=True)
            rows=[]
            for phase,cell,worker,core,enabled in trials(None,False,False,False,True):
                cmd=trial_command(live,last,mode if cell==3 else 0,phase in ("oracle","verify"),cell,phase=="profile",
                                  "x",bundle=enabled)
                self.assertEqual((cmd.count("tocaBundle"),cmd[cmd.index("tocaBundle")+1]),(1,str(int(enabled))))
                values=[int(enabled),*(int(enabled)*x for x in device.HOST[game][2])]
                raw="[bundle-object] "+device.arm.OBJECT+"\n[toca-bundle] "+" ".join(map(str,values))+"\n"
                sequences=device.receipt(raw,game,enabled)
                for bad in (raw+raw,raw+"[bundle-check] 8100",raw[1:],raw.rstrip()+"1"):
                    with self.assertRaises(ValueError): device.receipt(bad,game,enabled)
                rows.append(dict(phase=phase,cell=cell,worker=worker,bundle=enabled,sequences=sequences,
                                 metrics={k:20. if enabled else 22. for k in toca_split.METRICS},
                                 audio=dict(race=dict(xruns=0))))
            self.assertTrue(toca_split.compare(game,rows,bundle=True)["improved"])
            for bad in (dict(bundle=1),dict(worker=True),dict(role=False),dict(sequences=rows[0]["sequences"]),
                        *(dict(sequences=dict(sequences,**{k:v+1})) for k,v in sequences.items())):
                with self.assertRaises(ValueError): toca_split.compare(game,[*rows[:-1],dict(rows[-1],**bad)],bundle=True)

    def test_count_boundaries(self):
        log="[bundle-check] 8100 3 2 1 4 2 33\n[toca-bundle] 1 3 2 1 4 2 33"
        blocks=[dict(first=8000,unpack={op+"/0":[n,0,0] for op,n in
                                       (("6C",7),("74",7),("6E",5),("68",7))})]
        self.assertEqual(bundle.coverage(log,blocks)["vertices"],33)
        for bad in (log.replace("3 2","4 2"),log.replace("8100","8200"),log.replace("33","6"),
                    log.replace("1 4","2 4"),log.replace("2 33","2 32",1),log+"\n"+log):
            with self.assertRaises(ValueError): bundle.coverage(bad,blocks)

    def test_stock_dma(self):
        base=Path("engine/runtime/src").resolve()
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not (base/"vif.cpp").exists(): self.skipTest("staged runtime required")
        # Reuse the complete trace (private registers, pending data, both VU
        # memories, history, IRQs and deferred reads) of the pinned DMA test.
        code=(bundle.SRC/"test_toca_stream.cpp").read_text()
        code=once(code,code[code.index("    serial_nops=0;"):code.index("    transfer_words(unit,tape")],
                  "    toca_bundle::enabled=fast;\n")
        code=once(code,code[code.index("    assert((serial_nops"):code.index("    return trace;")],
                  "    toca_bundle::enabled=false;\n")
        code=once(code,"int main(){","int original(){")
        code=code.rstrip()[:-1]+"    return 0;\n}\n"+(bundle.SRC/"test_toca_bundle.cpp").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            bundle.generate(base,d)
            (d/"dma.cpp").write_text(code)
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            "-ffunction-sections","-Wl,--gc-sections","-I",d,"-I",base,"-I",base.parent/"include",
                            "-I",bundle.SRC,d/"dma.cpp","-o",d/"check"],check=True)
            for value in ("0","1"):
                subprocess.run([d/"check"],env=dict(os.environ,PS2_VIF_DEFER=value),check=True)
