import struct
import tempfile
import unittest
from pathlib import Path

from armsx2_run import compare_fifo, ladder
from gs_audit import HEADER, MAGIC, RANGE, ROW, messages, sega_downloads
from gs_convert import palette, privileged, vertex
from gs_divergence import decode
from gs_snapshot import PRIVILEGED, GS_BYTES, GS_SIZE, VRAM
from dtm_turn import check_sample,display_page
import rig_route


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.head=RANGE.pack(MAGIC,1,16,20,21,1,0,0)
        self.request=HEADER.pack(36,16,1,16)+struct.pack("<QQ",1024,0)
        self.reply=HEADER.pack(37,16,1,16)+bytes(range(16))
        self.gif=HEADER.pack(1,16,2,1)+bytes(range(16))

    def sample(self,extra):
        body=self.head
        for f in range(16,21):
            body+=HEADER.pack(5,0,f,0)+self.gif*2
            if f==16: body+=extra
            body+=HEADER.pack(6,48,f+1,0)+bytes(48)
        return body

    def test_keep_duplicate_gif_and_fifo(self):
        rows=list(messages(self.sample(self.request+self.reply)))
        self.assertEqual(len(rows),22)
        self.assertEqual(rows[1],rows[2])
        self.assertEqual(rows[4],(16,37,1,16,bytes(range(16))))

    def test_rig_tape_retains_gif_and_only_the_present_header(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"rig-gif.bin"
            body=bytearray()
            for f in range(9430,9438):
                for kind,n,x,y,p in ((5,0,f,0,b""),(1,16,2,1,bytes(range(16))),(6,48,f+1,0,b"")):
                    body.extend(struct.pack("<6I",f,kind,n,x,y,len(p))+p)
            path.write_bytes(body)
            def check(gif):
                old=rig_route.messages(path,9430)
                for f in range(9430,9438):
                    check_sample(old,1,f,5,f,0,b"")
                    check_sample(old,2,f,1,2,1,gif)
                    check_sample(old,3,f,6,f+1,0,bytes(48))
                self.assertIsNone(next(old,None))
            check(bytes(range(16)))
            with self.assertRaises(ValueError): check(bytes(16))
        for page in (0,128):
            payload=struct.pack("<6Q",0x8023,1,4096+page,4096+page,0x1fe9fb020492a0,0x1fe9fb0204829e)
            buf=bytearray(24+45*8)
            struct.pack_into("<3Q",buf,0,9347,11,0)
            for i in (30,43): struct.pack_into("<QQ",buf,24+i*8,0x80000+(page^128),0x1000100)
            self.assertEqual(display_page(buf,9350,9347,11,payload),page)
            with self.assertRaises(ValueError): display_page(buf,9350,9347,11,payload[:-1]+b"\x01")
            buf[24+43*8]^=128
            with self.assertRaises(ValueError): display_page(buf,9350,9347,11,payload)

    def test_returned_fifo_is_independent_of_the_oracle(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"gs-packets.bin").write_bytes(self.sample(self.request+self.reply))
            receipt=root/"returned"
            row=struct.pack("<4I",5,16,16,16)+bytes(range(16))
            receipt.write_bytes(row)
            self.assertEqual(compare_fifo(root,receipt)["bad"],0)
            receipt.write_bytes(row[:-1]+b"\x07")
            result=compare_fifo(root,receipt)
            self.assertEqual((result["bad"],result["different"]),(1,1))
            self.assertEqual(result["first"],dict(command=5,marker=16,byte=15,expected=15,actual=7))
            for bad in (row[:12]+bytes(4)+row[16:],row[:-1],row+row):
                receipt.write_bytes(bad)
                with self.assertRaises(ValueError): compare_fifo(root,receipt)

    def test_invalid_fence_and_transfers(self):
        for extra in (self.request,self.reply,self.request+self.gif+self.reply,
                      self.request+HEADER.pack(37,32,2,16)+bytes(32),
                      HEADER.pack(1,16,1,3)+bytes(16),HEADER.pack(7,8,2,0)+bytes(8),
                      HEADER.pack(32,16,0x12001000,17)+bytes(16),
                      (HEADER.pack(32,16,0x12001000,16)+struct.pack("<QQ",123,0))+self.request.replace(
                          struct.pack("<Q",1024),struct.pack("<Q",122))+self.reply):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                list(messages(self.sample(extra)))

    def test_truncation_or_surplus(self):
        raw=self.sample(b"")
        for data in (raw[:31],raw[:-1],raw[:-64],raw+raw[32:]):
            with self.assertRaises(ValueError): list(messages(data))

    def test_partial_z24_pixels_cross_both_slices(self):
        setup=HEADER.pack(1,96,2,6)+struct.pack("<12Q",0x1000000000008005,14,0x31081800,0x50,
                0,0x51,0x400000004,0x52,0,0x61,1,0x53)
        def capture(offsets):
            body=self.head
            for f in range(16,21):
                body+=HEADER.pack(5,0,f,0)+setup
                for off in offsets:
                    body+=HEADER.pack(36,16,1,f)+struct.pack("<QQ",1024,off)
                    body+=HEADER.pack(37,16,1,f)+bytes(range(off,off+16))
                body+=HEADER.pack(6,48,f+1,0)+bytes(48)
            return body
        self.assertEqual(sega_downloads(capture([0,16,32]))["bytes"],5*48)
        for offsets in ([0,16],[0,16,16],[0,32,16]):
            with self.assertRaises(ValueError): sega_downloads(capture(offsets))

    def test_external_register_mapping(self):
        state=bytes(8+GS_BYTES)+PRIVILEGED.pack(*range(19),0,100,1)
        regs=privileged(state)
        self.assertEqual(len(regs),8192)
        self.assertEqual([struct.unpack_from("<Q",regs,i)[0] for i in
                          (112,128,144,160,4096,4112,4160,4224)],[7,9,8,10,0x200f,16,17,18])
        v=struct.pack("<9IB3x",10,20,0xffffffff,0x88776655,0x80000000,42,45,33,44,55)
        self.assertEqual(struct.unpack("<8I",vertex(v,0)),(42,45,0x88776655,0x80000000,
                         10+(20<<16),0xffffffff,33+(44<<16),55))

    def test_palette_bank_conversion(self):
        pairs=struct.pack("<256I",*(i|(255-i)<<16 for i in range(256)))+bytes(1024)
        banks=struct.unpack("<512H",palette(pairs))
        self.assertEqual(banks,tuple(range(256))+tuple(range(255,-1,-1)))
        narrow=struct.pack("<512I",*range(512))
        self.assertEqual(struct.unpack("<512H",palette(narrow)),tuple(range(512)))
        with self.assertRaises(ValueError): palette(pairs[:-4]+struct.pack("<I",1))

    def test_prefix_rejects_out_of_order_or_missing_pages(self):
        initial=bytes(4)+b"".join(struct.pack("<I",i)+bytes(4096) for i in range(0,VRAM,4096))+b"\xff"*4
        delta=struct.pack("<II",6,4096)+b"\x07"*4096+b"\xff"*4
        self.assertEqual([(n,image[4096]) for n,image in decode(initial+delta)],[(0,0),(6,7)])
        for data in (initial[:-1],initial[:4]+initial[4104:],initial+delta+delta,initial+delta[:-5]):
            with self.assertRaises(ValueError): list(decode(data))

    def test_ladder_checks_order_swizzle_and_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"gs-begin.bin").write_bytes(bytes(GS_SIZE))
            with (root/"gs-pictures.bin").open("wb") as file:
                file.write(struct.pack("<3Q",101,77,5))
                file.seek(24+GS_BYTES+4*1536)
                file.write(b"RGBA")
                file.truncate(ROW)
            blob=bytearray(struct.pack("<8I",0x4f525347,1,3,24576,0,1,0,0))
            for i,(base,tag,command) in enumerate(((0,0,0),(4096,0x20000,6),(0,1,76))):
                blob.extend(struct.pack("<12I",base,8,0,0,0,64,32,tag,i*8192,8192,0,command))
            blob.extend(bytes(24576))
            file=root/"ladder"
            file.write_bytes(blob)
            self.assertEqual(ladder(file,root,1)["different_pictures"],[101])
            pixel=32+3*48+16384+4*(16*64+32)
            blob[pixel:pixel+4]=b"RGBA"
            file.write_bytes(blob)
            self.assertEqual(ladder(file,root,1)["different_pictures"],[])
            for offset in (32+48*3,32+48+44,32+96+44):
                bad=bytearray(blob)
                bad[offset]^=1
                file.write_bytes(bad)
                with self.assertRaises(ValueError): ladder(file,root,1)
