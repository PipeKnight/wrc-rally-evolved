import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from floor_report import paired, placement, register_bytes, summarize, thread_times
from pilot_manifest import file_hash
from floor_series import matrix
from floor_plan import audit


class FloorTests(unittest.TestCase):
    def test_vertex_padding_is_not_fog_or_gs_state(self):
        state=bytearray(2536*2)
        clean=register_bytes(state)
        for i in (401,442,483): state[2536+i]=0xab
        self.assertEqual(register_bytes(state),clean)
        for i in (360,364,400,440,480,484,488,2535):
            state[2536+i]=1
            self.assertNotEqual(register_bytes(state),clean)
            state[2536+i]=0
        with self.assertRaises(ValueError): register_bytes(state[:-1])

    def test_isolate_producer_wait_cpu_and_reject_migration(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"floor-placement.txt"
            rows=[f"{f} 6 6 "+("2592000 864000" if not f%4 else "-1 -1")+f" {f*150000}\n"
                  for f in range(100,201)]
            def read(rows):
                path.write_text("".join(rows))
                return placement(path.parent,dict(floor_core=6,placement_sha256=file_hash(path)),100,200,main)
            main=dict(cores={6:100},cpu=24)
            self.assertEqual(read(rows)["policy3_khz"],{2592000:26})
            self.assertEqual(main["active_cpu"],23.85)
            with self.assertRaises(ValueError): read(rows[1:])
            rows[78]=rows[78].replace("6 6 ","6 7 ")
            with self.assertRaises(ValueError): read(rows)

    def test_scoped_bounds_overlap_and_pair_order(self):
        state=dict.fromkeys(("model","android","build","low_power","thermal","wakefulness",
                            "policy3_max_khz","policy7_max_khz"),"stable")
        trials=[]
        for i,(level,mode) in enumerate(matrix("O1",("normal","sink","parsed"))):
            wall={"normal":51,"sink":33,"parsed":31}[mode]
            times=dict(main=dict(cpu=28 if level=="O1" else 24,wall=wall),
                       vu=dict(cpu=26),render=dict(cpu=12 if mode=="parsed" else 15))
            trials.append((level,mode,str(i),times,dict(before=state,after=state.copy(),route=dict(hz=50))))
        self.assertEqual(paired(trials)["sink"]["cpu_delta_ms"],[4,4,4])
        self.assertEqual(summarize(trials)["O3"]["gs_ceiling_ms"],25)
        self.assertEqual(summarize(trials)["O1"]["cpu_gap_ms"],8)
        for _,_,_,t,_ in trials:
            t["vu"].update(ring=3,empty=1)
            t["main"].update(active_cpu=23,other=2)
        self.assertEqual(summarize(trials)["O3"]["retained_cpu_ms"],23)
        with self.assertRaises(ValueError): paired(trials[:6]*3)
        trials[-1][-1]["after"]["thermal"]="changed"
        with self.assertRaises(ValueError): paired(trials)

    def test_motegi_exclusion_uses_ntsc_and_full_500_field_trace(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"floor-threads.txt"
            rows=[f"{t} {f} {20000000*f} {18000000*f} 3 0 0 0 0 {f*1500000} 0\n"
                  for t in (0,2) for f in range(6500,7001)]
            path.write_text("".join(rows))
            threads=thread_times(path.parent,6500,6900,False)
            trials=[("stock",mode,mode,threads,dict(route=dict(hz=60))) for mode in ("normal","sink","parsed")]
            result=summarize(trials)["stock"]
            self.assertEqual(result["cpu_gap_ms"],-.16667)
            self.assertEqual(result["sink_wall_gap_ms"],3.33333)
            path.write_text("".join(rows[:-1]))
            with self.assertRaises(ValueError): thread_times(path.parent,6500,6900,False)

    def test_incomplete_worker_or_hidden_download_is_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"floor-threads.txt"
            rows=[f"{t} {f} {10000000*f} {7000000*f} 3 0 0 0 0 {f*1500000} 0\n"
                  for t in (0,2) for f in range(10,211)]
            path.write_text("".join(rows))
            self.assertEqual(thread_times(path.parent,10,110,False)["main"]["ring"],1.5)
            with self.assertRaises(ValueError): thread_times(path.parent,10,110,True)
            path.write_text("".join(r if int(r.split()[1])<110 else r.replace(" 3 0 0 0 0 "," 3 0 0 1 0 ") for r in rows))
            with self.assertRaises(ValueError): thread_times(path.parent,10,110,False)

    def test_floor_plan_rejects_bad_guest_and_transfer_streams(self):
        cc=shutil.which("c++")
        if not cc or not Path("/usr/include/zlib.h").is_file(): self.skipTest("C++ and zlib required")
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"control"
            source=r"""
#include "floor_probe.hpp"
int main(int argc,char** argv){
    using namespace floor_probe;
    int fault=std::atoi(argv[2]);
    configure(std::atoi(argv[1]),100,201,".");
    Byte pad[]={0xff,0x79,0x5a,0xff},mem[32]{},regs[48]{};
    for(unsigned f=70;f<201;++f){
        if(f==80 && fault==1) mem[31]=1;
        if(f==115 && fault==2) pad[3]=0x7f;
        state(f,900*f,112*f,regs,48,regs,16,mem,32,mem,32);
        guest.put(snapshots.pos,f,"hardware-size");
        poll(f,pad,4);
        if(f!=160 || fault!=3) floor_probe::read(f,900*f+(fault==4),0x1000+(fault==5),2+(fault==6));
        message(5,f,0,nullptr,0);
        message(1,3,2,mem,32);
        if(f==120 && fault==7) mem[20]=2;
        message(1,3,2,mem,32);
        if(f==128 && fault==8) message(7,1,1,mem,16);
        message(6,f+1,0,regs,48);
        draws.put(f*10,f,"primitive-count");
        draws.put(0,f,"GS-registers");
    }
    return finish(".")?0:1;
}
"""
            subprocess.run([cc,"-std=c++20","-I",str(Path(__file__).parent),"-x","c++","-","-lz","-o",str(exe)],
                           input=source,text=True,check=True)
            for mode in (1,2,3):
                subprocess.run([str(exe),str(mode),"0"],cwd=d,capture_output=True,check=True)
            plan=(Path(d)/"floor-plan.bin").read_bytes()
            polls=[f"{f} 0 ff795aff" for f in range(70,201)]
            summary=audit(plan,100,201,polls)
            self.assertEqual(summary["primitives"],10)
            self.assertEqual(summary["snapshots"],131*(48+16)+2*(32+32))
            self.assertEqual(summary["reads"],{"0x1000":131})
            self.assertEqual(summary["path3"],64)
            with self.assertRaises(ValueError): audit(plan,100,201,polls[1:])
            with self.assertRaises(ValueError): audit(plan[:-8],100,201,polls)
            for index,label in enumerate(("EE-RAM","SIO2-data","read-address","read-clock",
                                          "read-address","read-response","payload","unsupported-message"),1):
                trial=subprocess.run([str(exe),"3",str(index)],cwd=d,capture_output=True,text=True)
                self.assertEqual(trial.returncode,1)
                self.assertIn("[floor-error] "+label,trial.stderr)

    def test_preparsed_path_uses_live_data_and_checks_packet_lengths(self):
        cc=shutil.which("c++")
        if not cc or not Path("/usr/include/zlib.h").is_file(): self.skipTest("C++ and zlib required")
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"plan"
            source=r"""
#include "floor_probe.hpp"
#include <cassert>
using U=std::uint64_t;
using I=std::uint32_t;
using Byte=std::uint8_t;
struct Path { I flg; };
struct Reg128 { U d[2]; };
struct GsSink {
    std::vector<U> result;
    void tag(const Path& p,const Reg128& q){result.push_back(q.d[0]+p.flg);}
    void packed(I reg,const Reg128& q){result.push_back(q.d[1]+reg);}
    void packed_run(const Byte* d,I n,U regs,I nreg,I reg){result.push_back(d[0]+n+regs+nreg+reg);}
    void reglist(I reg,U v){result.push_back(v+reg);}
    void image(const Byte* d,I n){result.push_back(d[0]+n);}
};
#include "floor_gif.hpp"
int main(){
    floor_probe::mode=floor_probe::Record;
    PlanSink recorder;
    Reg128 data[7]={{{10,0}},{{20,99}},{{40,0}},{{50,0}},{{60,0}},{{70,0}},{{80,90}}};
    recorder.tag({1},data[0]);
    recorder.reglist(2,data[1].d[0]); // odd list, next tag is aligned
    recorder.tag({2},data[2]);
    recorder.image((Byte*)&data[3],1);
    recorder.tag({0},data[4]);
    recorder.packed_run((Byte*)&data[5],1,43,3,2);
    recorder.packed(14,data[6]);
    PlanSink::emit(0);
    auto play=[&](I n,bool good){
        GsSink sink;
        floor_probe::ops.pos=0;
        assert(PlanSink::replay(sink,(Byte*)data,n)==good);
        return sink.result;
    };
    assert(play(7,true)==recorder.result);
    data[6].d[1]=100;
    assert(play(7,true).back()==114);
    play(6,false);
    floor_probe::ops.v.pop_back();
    play(7,false);
}
"""
            subprocess.run([cc,"-std=c++20","-I",str(Path(__file__).parent),"-x","c++","-","-lz","-o",str(exe)],
                           input=source,text=True,check=True)
            subprocess.run([str(exe)],cwd=d,check=True)
