import struct
import tempfile
import unittest
from pathlib import Path

from rig_report import bench_trials, check_pad, intervals, match_images, paired_noise, same_route, slow_window, speed_gate
from rig_route import dtm_inputs, messages, packets
from rig_sample import compare_streams, path3_reuse, traffic, wrap_pressure
from ordered_live import evaluate


class RigTests(unittest.TestCase):
    def test_ordered_pairs_require_all_gains_and_independent_latency_limit(self):
        def trial(ms,delay=130):
            return dict(wall_ms=ms,p95_ms=53,p99_ms=59,worst100_ms=48,poll_to_next_buffer_p95_ms=delay)
        aa=[trial(50),trial(51,131)]*3
        ab=[trial(50),trial(44),trial(42),trial(50),trial(50),trial(45)]
        result=evaluate(aa,ab)
        self.assertEqual(result["savings"],[12,16,10])
        self.assertTrue(result["timing_pass"])
        self.assertFalse(evaluate(aa,ab[:-1]+[trial(50)])["timing_pass"])
        ab[2]=ab[5]=trial(42,132)
        result=evaluate(aa,ab)
        self.assertEqual(result["regressions"],["poll_to_next_buffer_p95_ms"])
        self.assertFalse(result["timing_pass"])
        with self.assertRaises(ValueError): evaluate([trial(40),trial(42)]*3,ab)
        modest=[trial(v) for v in (50,47,47,50,50,47)]
        self.assertTrue(evaluate(aa,modest)["timing_pass"])
        ntsc=evaluate(aa,modest,"toca3")
        self.assertTrue(ntsc["timing_pass"])
        self.assertAlmostEqual(ntsc["remaining_ms"],47-1000/60)

    def test_promotion_uses_control_rate_and_paired_throughput(self):
        for hz in (50,60):
            for progress,minimum in ((55,5),(69.99,5),(70,2),(88.34,2),(89.99,2),(90,1),(94.49,1),(100,1)):
                a=100000/(hz*progress)
                def check(gain,noise=.19,tails=()):
                    b=a/(1+gain/100)
                    return speed_gate(hz,a,b,[100*(a-b)/a]*3,noise,tails)
                result=check(minimum)
                self.assertEqual(result["minimum_gain_pct"],minimum)
                self.assertTrue(result["timing_pass"])
                self.assertAlmostEqual(result["median_gain_pct"],minimum)
                self.assertFalse(check(minimum-.01)["timing_pass"])
                self.assertFalse(check(minimum,tails=["p99_ms"])["timing_pass"])
        self.assertFalse(check(1,noise=.995)["timing_pass"])
        self.assertFalse(speed_gate(50,21,20,[1.5,0,2],.1,[])["timing_pass"])
        with self.assertRaises(ValueError): speed_gate(50,21,20,[1.5,2],.1,[])

    def test_wrap_bound_matches_an_exhaustive_small_ring(self):
        for sizes in ([64,64,32,64],[16]*16,[64,48,48,64,16],[32,32,64]):
            used=[]
            for start in range(0,256,16):
                head=start
                for n in sizes:
                    if head%256+n>256: head+=256-head%256
                    head+=n
                used.append(head-start)
            self.assertEqual(wrap_pressure(sizes,256),
                             (256-sum(sizes),sum(n>256 for n in used),max(0,max(used)-256)))
        with self.assertRaises(ValueError): wrap_pressure([80],256)

    def test_noise_compares_neighbors_not_the_total_range(self):
        times=[50,51,40,38,45,46]
        self.assertEqual(paired_noise(times),2)
        self.assertEqual(paired_noise(times,relative=True),5)
        with self.assertRaises(ValueError): paired_noise(times[:-1])

    def test_equal_input_is_not_enough_for_replay(self):
        manifest=dict(apk="a",route_id="b",inputs={},surface="ImageReader",audio=False,
                      scale=1,observed={},route=dict(start=100,limit=101))
        rows={100:[100,1,2,3,200,7,0,1,0,1],101:[101,2,3,4,300,9,1,1,0,1]}
        polls=[(100,"ff795a")]
        reference=(manifest,rows,polls,{})
        candidate={k:list(v) for k,v in rows.items()}
        candidate[100][1]=1000
        same_route("trial",reference,(manifest,candidate,polls,{}))
        with self.assertRaisesRegex(ValueError,"SIO2 divergence"):
            same_route("trial",reference,(manifest,candidate,[],{}))
        candidate[101][6]+=0.01
        with self.assertRaisesRegex(ValueError,"field 101"):
            same_route("trial",reference,(manifest,candidate,polls,{}))

    def test_bench_measures_render_marker_not_host_frame(self):
        stats="[rig-bench] vblank=44 field=9005 capturing=0 mobile=0\n"
        stats+="[bench] capturing the chip work of vblank 45 (game frame 9010)\n"
        stats+="[rig-bench] vblank=45 field=9006 capturing=1 mobile=0\n"
        stats+="".join(f"[rig-trial] {i} 3.125 {name}\n"
                       for name in ("restore only","everything","without raster","without decode","without snapshot",
                                    "raster, big runs only (over 8 tiles)","raster, small runs only (8 tiles or fewer)")
                       for i in range(3))
        stats+="[bench] memory after the frame: hash 1234567890abcdef\n"
        self.assertEqual(bench_trials(stats)[0],("45","9006"))
        with self.assertRaises(ValueError): bench_trials(stats.replace("mobile=0","mobile=1"))
        with self.assertRaises(ValueError): bench_trials(stats.replace("field=9005","field=9004"))
        with self.assertRaises(ValueError): bench_trials(stats.replace("[rig-trial] 2 3.125 everything\n",""))
        with self.assertRaises(ValueError): bench_trials(stats.split("memory after")[0])

    def test_slide_one_field_past_block_boundary(self):
        ends={0:0}
        for i in range(1,201):
            ends[i]=ends[i-1]+(30 if 1<i<=101 else 10)*1000000
        summary=intervals(ends,0,200)
        self.assertEqual(summary["wall_ms"],20)
        self.assertEqual(summary["worst100_ms"],30)
        self.assertEqual(summary["worst100_start"],1)
        self.assertEqual(summary["p99_ms"],30)

    def test_slow_window_keeps_boundaries_aligned_across_trials(self):
        clocks=[]
        for trial in range(6):
            clock=[0]
            for f in range(230):
                dt=2000 if trial==0 and f==0 else (22 if 130<=f<230 else 15)
                clock.append(clock[-1]+dt*1000000)
            clocks.append(clock)
        self.assertEqual(slow_window(clocks,0,230),(130,22))

    def test_input_shift_preserves_menu_and_releases(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"run.inputs"
            p.write_text("pal 1\nstart state next.state frame 7169\n"
                         "p1 7170 0000 128 128 128 128 255 255 1\n"
                         "p1 7210 4000 128 128 128 128 255 255 1\n"
                         "p1 7222 0000 128 128 128 128 255 255 1\n"
                         "p1 8320 4000 128 128 105 128 255 255 1\n"
                         "p1 8400 0000 128 128 128 128 255 255 1\n")
            lines=dtm_inputs(p,8500,7).splitlines()
            self.assertEqual(lines[7209],b"7210 16384 128 128 255 0")
            self.assertEqual(lines[8325],b"8326 0 128 128 0 0")
            self.assertEqual(lines[8405],b"8406 16384 105 128 255 0")
            self.assertEqual(lines[8406],b"8407 0 128 128 0 0")

    def test_sio2_wire_bytes(self):
        # Cross and Square together, partial throttle, full brake.
        raw=bytes.fromhex("ff795aff3f808069800000000000007fff00000000")
        check_pad(raw,[0,105,128,127,255])
        for wrong in ([0,105,128,255,255],[0,105,128,0,255],[0,128,128,127,255]):
            with self.assertRaises(ValueError): check_pad(raw,wrong)
        for size in (9,17,20):
            with self.assertRaises(ValueError): check_pad(raw[:size],[0,105,128,127,255])

    def test_acquisition_drop_cannot_shift_input_latency(self):
        rows={f:[0]*10+[t] for f,t in enumerate((0,100,0,200))}
        self.assertEqual(match_images(rows,[101,205]),{1:101,3:205})
        for images in ([205],[99,201],[205,205]):
            with self.assertRaises(ValueError): match_images(rows,images)

    def test_equal_packets_can_rewrite_the_same_destination(self):
        setup=struct.pack("<12Q",4<<60|1,0xeeee,0,0x50,0,0x51,1<<32|4,0x52,0,0x53,2<<58|1,0)
        empty=struct.pack("<12Q",4<<60|1,0xeeee,0,0x50,0,0x51,0,0x52,0,0x53,2<<58,0)
        data=setup+bytes(16)+empty+setup+b"x"*16
        def packet(f,payload): return f,1,len(payload),3,len(payload)//16,payload
        summary=path3_reuse([packet(2,data),packet(3,data)])
        self.assertEqual(summary["writes"],2)
        self.assertEqual(summary["empty_images"],1)
        self.assertEqual(summary["rewritten_with_different_data"],1)
        self.assertEqual(summary["bytes_to_those_destinations"],32)
        self.assertIsNone(path3_reuse([packet(2,data),packet(3,data[:-1]+b"y")]))
        with self.assertRaises(ValueError): path3_reuse([packet(2,data[:-16])])

    def test_gif_markers_and_split_packets(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample"
            def interval(i,path=2,present=1):
                header=struct.pack("<6I",i,5,0,i,0,0)
                image=struct.pack("<6I",i,1,16,path,1,16)
                other=struct.pack("<6I",i,1,16,1,1,16)+bytes(16)
                end=struct.pack("<6I",i,6,48,i+present,0,0)
                return header+image+struct.pack("<QQ",2<<58|1,0)+other+image+bytes(16)+end
            prefix=b"".join(interval(i) for i in range(100,107))
            p.write_bytes(prefix+interval(107))
            self.assertEqual(packets(p,100)["bytes"],8*48)
            counts,queue=traffic(messages(p,100))
            self.assertEqual((counts[2]["image"],counts[2]["continuations"]),(8*16,8))
            self.assertEqual(queue[100],16+3*32+64)
            original=list(messages(p,100))
            altered=bytearray(p.read_bytes())
            altered[-25]^=1
            p.write_bytes(altered)
            with self.assertRaisesRegex(ValueError,"field 107 record 39 path 2 qword 0 byte 15"):
                compare_streams(original,messages(p,100))
            for bad in (interval(107)[:-1],interval(107)[:-25],interval(107,0x201),
                        interval(107,present=0),interval(106),interval(107)[:-24]):
                p.write_bytes(prefix+bad)
                with self.assertRaises(ValueError): packets(p,100)
