"""Host-only checks. No disc, ADB, shaders or title code needed."""
import io
import unittest
from analyze_cpu import aggregate
from mobile_batch import indexed_dispatch, indexed_gpu

class ProfileTests(unittest.TestCase):
    def test_device_mesh_audit(self):
        from run_pilot import mesh_summary
        rows="".join(f"[layout-fit] layout={k} eligible=8 fullrank=7 projected=6\n" for k in range(4))
        rows+="[object-cache] unique=2 hits=5 uploadedHits=3 refused=0\n"
        with self.assertRaises(RuntimeError):
            mesh_summary(rows)
        rows+="[object-gpu] submitted=2 bytes=1776 writes=1 capacity=1818624\n"
        self.assertEqual(mesh_summary(rows)["already_queued"],3)
        for bad in ("submitted=1","bytes=1775","writes=0","projected=8","uploadedHits=6"):
            import re
            with self.assertRaises(RuntimeError):
                mesh_summary(re.sub(bad.split("=")[0]+r"=\d+",bad,rows))

    def test_ranges_are_half_open_and_samples_keep_their_thread(self):
        symbols="100 10 t a\n110 3 T b\n200 10 r data\n"
        raw="[sample-0] 100 10f 110 0 113\n[sample-1] 111 200\n"
        main,gpu=aggregate(raw,io.StringIO(symbols))
        self.assertEqual(main,dict(a=2,b=1,external=1,unknown=1))
        self.assertEqual(gpu,dict(b=1,unknown=1))

    def test_no_symbols(self):
        with self.assertRaises(ValueError):
            aggregate("",[])

    def test_dispatch_refuses_unrecognized_source(self):
        with self.assertRaises(ValueError):
            indexed_dispatch("bool loaded_at() { return false; }")

    def test_partial_decode_keeps_its_row_bounds(self):
        code = """if (!same_key(o, w)) continue;
        if (d.v0 <= req_v0 && req_v1 <= d.v1) {
            w[24] = d.offset - (d.v0 << tw);
        }"""
        self.assertEqual(indexed_gpu(code), code)
        with self.assertRaises(ValueError):
            indexed_gpu(code.replace("req_v1 <=", "req_v1 >"))

    def test_dispatch_preserves_the_validation_of_new_modules(self):
        original="""if (m.fixed_base && pc - m.fixed_base < m.size && loaded_at(m, m.fixed_base)) {
                if (std::any_of(g_instances.begin(), g_instances.end(), [&](const Instance &i) { return i.module == &m; })) continue;
                add_instance();
            }"""
        updated=indexed_dispatch(original)
        self.assertEqual(indexed_dispatch(updated), updated)
        self.assertEqual(updated.count("loaded_at(m, m.fixed_base)"),1)
        self.assertLess(updated.index("std::any_of"),updated.index("if (!loaded_at"))
        self.assertLess(updated.index("if (!loaded_at"),updated.index("add_instance()"))

    def test_depth_conversion_endpoints_and_precision(self):
        import struct
        def convert(x):
            z,=struct.unpack("<f",struct.pack("<f",x/2**32))
            return min(0xffffffff,int(z*2**32))
        for x in [0,1,100,2**24-1,2**24,2**31,0xffffff00,0xffffffff]:
            self.assertEqual(convert(x),x)
        self.assertNotEqual(convert(2**24+1),2**24+1)

if __name__=="__main__":
    unittest.main()
