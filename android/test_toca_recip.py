"""Check per-program evidence from the shadow, standalone and both timing arms."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from sound_audit import SELECTOR
import toca_recip as recip
import toca_recip_arm as arm
import toca_recip_device as device
import toca_split


class Quotient(unittest.TestCase):
    def test_shadow_needs_correct_program_boundaries(self):
        for key,programs in recip.PROGRAMS.items():
            rows={f"{k}/{pc}/0/0":[n,n+2,0] for k,(pc,_,n) in programs.items()}
            block=dict(first=5100,programs=rows)
            kicks=sum(v[1] for v in rows.values())
            visits=[v[0] for v in rows.values()]
            def line(f=5200,n=100,q=kicks,m=2,err=0,counts=visits):
                return "[recip-check] "+" ".join(map(str,[f,n,q,m,err,*counts]))
            self.assertEqual(recip.coverage(line(),key,[block])["kicks"],kicks)
            for bad in (line(f=5100),line(n=0),line(q=kicks-1),line(m=0),line(m=kicks),
                        line(err=1),line(counts=visits[::-1]),line(counts=visits[1:]),line()+"\n"+line(),""):
                with self.assertRaises(ValueError): recip.coverage(bad,key,[block])
            with self.assertRaises(ValueError): recip.coverage(line(),key,[dict(block,programs={})])

    def test_wrong_q_latency_rejected_even_with_matching_file_hash_fixture(self):
        key="CF97DA6E36A7A699"
        fixture=("template <bool kSticky>\nPS2_VU_BODY void vu1_"+key+"_b(){\n"
                 "vu::entry() - 568u; vu::interpret();\n"
                 "const std::uint32_t qb = fl.begin_q(r); vu::div(r, r.vf[0].w[3], r.vf[3].w[2]); "
                 "fl.end_q(r, qb, 7u);\n}\nvoid vu1_"+key+"(){\n}\n")
        for data in (fixture,fixture.replace("7u","8u"),fixture.replace("vf[0]","vf[1]"),
                     fixture.replace("568u","572u")):
            with patch.dict(recip.PROGRAMS,dtm={key:("0238",1,1)}), \
                    patch.object(recip,"HEADERS",{}),patch.object(Path,"read_text",return_value=data), \
                    patch.object(recip,"file_hash",side_effect=[*recip.UNITS["dtm"],
                    "89f66fce9299c2b884f231d2b7cb649c9faa3c2cd18d34105fd75a92d123e13a",
                    "b56ee7f4e20d1dadb3e6a6439a10898b15226d05211ae996abc6743e76c1685e",
                    "31b50b3de218a10da2cc66cf24712f2a1711f85b1c48944ca56554195dd9b22a"]):
                if data==fixture: self.assertEqual(recip.schedules(Path("."),"dtm")[0][key],fixture)
                else:
                    with self.assertRaises(ValueError): recip.schedules(Path("."),"dtm")

    def test_standalone_intentional_fallback_is_required(self):
        for key,cases in arm.CASES.items():
            n=sum(cases)
            head=f"recip pairs=28672 cases={n} variants={5*n} kicks={6*n} multiple=1"
            rows=[f"[recip-program] {k} {c*6}" for k,c in zip(recip.PROGRAMS[key],cases,strict=True)]
            good=[head,"[toca-recip] 1 1",*rows]
            self.assertEqual(arm.checked_lines(key,good[::-1]),good)
            for bad in ([head,"[toca-recip] 1 0",*rows],good[:-1],good+rows[:1],
                        [head.replace(f"kicks={6*n}","kicks=1"),*good[1:]],
                        [head.replace("multiple=1","multiple=0"),*good[1:]]):
                with self.assertRaises(ValueError): arm.checked_lines(key,bad)

    def test_comparison_requires_all_live_visits_and_no_fallback(self):
        self.assertEqual(SELECTOR["recip"],"leaf")
        for game,key in device.leaf.KEYS.items():
            results=[]
            for phase,cell,on in toca_split.PLACE_PLAN:
                marker=f"[leaf-object] {device.OBJECT[key]}\n[toca-recip] {int(on)} 0\n"
                lines=[f"[recip-program] {k} {visits if on else 0}" for k,(_,_,visits) in recip.PROGRAMS[key].items()]
                raw=marker+"\n".join(lines)
                packet=device.receipt(raw,game,on)
                self.assertEqual(sum(packet["visits"].values()),(17970466 if game=="toca2" else 22419664)*on)
                results.append(dict(phase=phase,cell=cell,worker=False,recip=on,vu_packet=packet,
                    metrics={k:20. if on else 22. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
                for bad in (raw+"0",raw+"\n[recip-check] 0",raw.replace(" 0\n"," 1\n",1),
                            raw[1:],marker+"\n".join(lines[::-1]),raw+"\n"+lines[0]):
                    with self.assertRaises(ValueError): device.receipt(bad,game,on)
            self.assertTrue(toca_split.compare(game,results,recip=True)["improved"])
            for i in (0,1,3,7,12,16):
                bad=deepcopy(results)
                bad[i]["vu_packet"]["visits"][next(iter(recip.PROGRAMS[key]))]+=1
                with self.assertRaises(ValueError): toca_split.compare(game,bad,recip=True)
            for flags in (dict(worker=True),dict(leaf=True),dict(recip=False),dict(vu_packet={})):
                with self.assertRaises(ValueError):
                    toca_split.compare(game,[*results[:-1],dict(results[-1],**flags)],recip=True)
