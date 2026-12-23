"""Check schedule hazards and the proof boundary between stock and affine VU1."""
import unittest

from sound_audit import SELECTOR
import toca_position as position
import toca_position_device as device
import toca_split


class Positions(unittest.TestCase):
    def test_interleaved_load_and_entry(self):
        head="".join(f"    v4u n{i} = vshadow(r.vf[{i}]);\n" for i in range(28,32))
        head+="    v4u nacc = vshadow(r.acc);\n"
        ops=["vmuld(n31, vsplat(n5[0]))","vmaddd(nacc, n30, vsplat(n5[1]))",
             "vmaddd(nacc, n29, vsplat(n5[2]))","vaddd(nacc, (v4u)((v4f)n28 * (v4f)vsplat(0x3F800000u)))"]
        load="n5 = vshadow(r.vf[5]);"
        code=head
        for i,op in enumerate(ops):
            code+=f"L_{i:04}: const v4u uv = {op}; fl.stick<15u, kSticky>(uv); "
            code+=("nacc = uv;" if i<3 else "n2 = uv;")+(load if i==2 else "")+"\n"
        out=position.specialize(code,31,"0000",2)
        self.assertIn("position = transform<2>(matrix, n5);",out)
        self.assertTrue(out.index("position.xyz;")<out.index(load)<out.index("position.position;"))
        for bad in (code+"goto L_0002;",code+"n30 = n20;",code.replace("L_0002:",load+"\nL_0002:"),
                    code.replace("L_0002:","vkick();\nL_0002:"),code.replace("n5[1]","n4[1]"),
                    code.replace("15u","14u"),code.replace("nacc = uv;","nacc = n1;")):
            with self.assertRaises(ValueError): position.specialize(bad,31,"0000",2)

    def test_counts_include_original_path(self):
        for key,programs in position.PROGRAMS.items():
            block={f"{k}/{pc}/0/0":[n,n+2,0] for k,(pc,_,n) in programs.items()}
            blocks=[dict(first=5100,programs=block)]
            counts=[v[0] for v in block.values()]
            kicks=sum(v[1] for v in block.values())
            text="[position-check] "+" ".join(map(str,[5200,sum(counts)-1,kicks,1,*counts]))+"\n"
            line="[position-count] 5200 1 "+" ".join(map(str,counts))
            self.assertEqual(position.coverage(text+line,key,blocks)["slow"],1)
            for bad in ("",line+"0",line.replace("5200 1 ","5200 0 "),line+"\n"+line,line.replace("5200","5100")):
                with self.assertRaises(ValueError): position.coverage(text+bad,key,blocks)

    def test_serial_selector(self):
        self.assertEqual(SELECTOR["position"],"leaf")
        for game,key in device.leaf.KEYS.items():
            results=[]
            for phase,cell,on in toca_split.PLACE_PLAN:
                lines=[f"[leaf-object] {device.OBJECT[key]}",f"[toca-position] {int(on)}"]
                lines.extend(f"[position-program] {k} {n if on else 0}" for k,(_,_,n) in position.PROGRAMS[key].items())
                raw="\n".join(lines)
                packet=device.receipt(raw,game,on)
                self.assertEqual(sum(packet["visits"].values()),(17970466 if game=="toca2" else 22419664)*on)
                results.append(dict(phase=phase,cell=cell,worker=False,position=on,vu_packet=packet,
                    metrics={k:20. if on else 22. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
                for bad in (raw+"0",raw+"\n[position-count] 1",raw+"\n[toca-normal] 1",raw[1:],raw+"\n"+lines[-1]):
                    with self.assertRaises(ValueError): device.receipt(bad,game,on)
            self.assertTrue(toca_split.compare(game,results,position=True)["improved"])
            for flags in (dict(worker=True),dict(matrix=False),dict(normal=False),dict(vu_packet={})):
                with self.assertRaises(ValueError):
                    toca_split.compare(game,[*results[:-1],dict(results[-1],**flags)],position=True)
            with self.assertRaises(ValueError): toca_split.compare(game,results,position=True,normal=True)
