"""Synthetic interlaced producers: no disc, renderer or capture required."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import tokyo_samples as samples
import tokyo_trace as trace
from tokyo_zero_samples import matched_rows


def bits(value):
    return struct.unpack("<I",struct.pack("<f",value))[0]


def triangle(field,index,prior,color):
    # At (0,0) an area-16 triangle has weights 1/2, 1/4, 1/4.
    # Constant texels and neutral modulation make the store exact.
    bp=4480 if field==2429 else 0
    a=[0]*128
    a[:12]=[2430,1,field,field-15,index,bp*64,prior,12,0,6720*64+1536,color,12]
    a[12:20]=[bits(.5),bits(.25),bits(.25),bits(.25),42,1,1,42]
    a[20:28]=[bits(128)]*4+[bits(8),bits(8),bits(1),0]
    a[28:32]=[0xea3a,256,0,0]
    a[32:36]=[color]*4
    a[38:52]=[1,bits(.5),bits(.5),0,color,1,color,bits(.5),bits(.5),0,0,1,0,color]
    a[63]=3<<16|3
    a[64:71]=list(map(bits,(-1,-1,3,-1,-1,3,1/16)))
    a[72:75]=[0x80808080]*3
    a[75:84]=[bits(8),bits(8),bits(1)]*3
    a[84]=42
    a[88:96]=[0xea3a,bp,10,0,0,6720,58,256]
    a[98]=a[99]=3<<16
    a[111]=65535
    a[118:]=[bp*256,10,0,86,0xffffffff,6720*256,10,16384,614,65535]
    return a


def records():
    color=0x80332211
    rows=[triangle(f,1,0,color) for f in range(2427,2431)]
    rows.insert(3,triangle(2429,2,color,0x80665544))
    display=[2430,2,2430,2415,2,4480*64,0xff665544,0x80665544,4480,10,0,0,0,640,448,1]+[0]*112
    return [[6]+[0]*127,*rows,display]


def pack(rows):
    return b"".join(samples.ROW.pack(*r) for r in rows)


def check(blob):
    return samples.journal(blob,6,2430,(0,0),b"\x44\x55\x66")


class PixelTraceTests(unittest.TestCase):
    def test_zero_display_boundary_is_a_submit_not_a_field_label(self):
        for field in (2700,12600):
            desktop=[(field,1,field-3+i,80+i,*triangle(2429,1,0,42)[4:]) for i in range(4)]
            labels=[field-3,field-2,field-1]+([field-1] if field==2700 else [])
            rows=[(field,1,f,100+i,*r[4:]) for i,(r,f) in enumerate(zip(desktop[-len(labels):],labels,strict=True))]
            display=(field,2,field,100+len(rows),0)
            left,right,summary=matched_rows(field,desktop,rows,display)
            self.assertEqual(len(left),len(rows))
            self.assertEqual([r[2] for r in right],[r[2] for r in left])
            self.assertEqual(summary["desktop_excluded"],4-len(rows))
            post=(field,1,field,display[3]+1,*rows[-1][4:])
            for bad in (rows[1:],rows[::-1],rows+[post],rows[:-1]+[post]):
                with self.assertRaises(ValueError): matched_rows(field,desktop,bad,display)
            for i in (3,4,5,8,52,60,88):
                last=list(rows[-1])
                last[i]^=1
                with self.assertRaises(ValueError): matched_rows(field,desktop,[*rows[:-1],tuple(last)],display)
            with self.assertRaises(ValueError): matched_rows(field,desktop,rows,(*display[:3],display[3]-1,0))

    def test_exact_interlaced_word_and_broken_records(self):
        blob=pack(records())
        _,result=check(blob)
        self.assertEqual(result["writer"],[2429,2414,2])
        self.assertEqual(result["counts"]["writes"],5)
        self.assertEqual(result["counts"]["filter_fused"],20)
        for bad in (blob[:-1],blob+bytes(512),blob[512:]):
            with self.assertRaises(ValueError): check(bad)
        # A different in-range command or primitive number is detectable
        # only with a paired journal (see the physical-key challenge below).
        for row,words in ((0,(0,1)),(2,(0,1,2,3,5,9,10,11,16,17,18,19,28,29,31,
                                      36,38,39,41,42,43,44,47,49,50,51,52,53,60,61,89,90,94,111,118)),
                          (6,(0,1,2,3,5,6,7,8,9,13,14,15,16))):
            for col in words:
                damaged=records()
                damaged[row][col]^=1
                with self.subTest(row=row,col=col),self.assertRaises(ValueError):
                    check(pack(damaged))
        for col,value in ((4,2048),(8,65536),(12,bits(-1)),(15,bits(float("inf"))),
                          (20,bits(64)),(70,0),(95,0)):
            damaged=records()
            damaged[3][col]=value
            with self.subTest(col=col),self.assertRaises(ValueError): check(pack(damaged))

    def test_one_invocation_preserves_order_but_gpu_allocation_can_vary(self):
        rows=records()
        rows[4][4]=rows[3][4]
        rows[4][8]=1
        left,_=check(pack(rows))
        for col in (6,8,96):
            damaged=[a.copy() for a in rows]
            damaged[4][col]^=1
            with self.subTest(col=col),self.assertRaises(ValueError): check(pack(damaged))
        right=[tuple((*a[:3],a[3]+7,*a[4:])) for a in left]
        result=trace.compare(2430,left,right[::-1])
        self.assertEqual((result["serial_delta"],result["different"]),(7,{}))
        for col in (0,1,2,3,4,8,52):
            damaged=list(right)
            a=list(damaged[0])
            a[col]^=1
            damaged[0]=tuple(a)
            with self.subTest(col=col),self.assertRaises(ValueError): trace.compare(2430,left,damaged)
        for col,name in ((15,"weight"),(25,"stq"),(32,"taps"),(70,"primitive"),(102,"setup")):
            a=list(right[0])
            a[col]^=1
            self.assertEqual(trace.compare(2430,left,[tuple(a),*right[1:]])["different"],{name:1})

    def test_device_samples_bound_to_manifest_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            log="".join(f"[sample] {f} records=6\n" for f in trace.TARGETS)
            for bad in (log+log,log.replace("=6","=512"),log.replace("=6","=0"),log.replace("2430","2429")):
                with self.assertRaises(ValueError): trace.sample_counts(bad)
            (folder/"runtime-waits.txt").write_text(log)
            hashes={}
            for name in trace.sample_counts(log):
                (folder/name).write_bytes(pack(records()))
                hashes[name]=trace.file_hash(folder/name)
            with patch.object(trace,"parse_trace",return_value="checked"):
                self.assertEqual(trace.device_samples(folder,dict(pixel_samples=hashes)),"checked")
                for bad in ({},dict(pixel_samples={}),dict(pixel_samples=dict(hashes,extra="stale"))):
                    with self.assertRaises(ValueError): trace.device_samples(folder,bad)
                (folder/"sample-2430.bin").write_bytes(pack(records())[:-1])
                with self.assertRaises(ValueError): trace.device_samples(folder,dict(pixel_samples=hashes))
