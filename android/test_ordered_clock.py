import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path, PureWindowsPath
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ordered_clock_audit as clock
import ordered_mixed as mixed
import ordered_polish as polish
import ordered_live
import ordered_sprite
import ordered_audit
import pilot_manifest
from check_ordered_map import tour_join
from dtm_bridge import match_increment
from dtm_raw import check_workers
from ordered_series import CONTROLS,increment_arms,screen_conditions
from gs_series import ordered_receipt,palette_coverage,ring_fields
from rig_report import world_tour_passes


def journal(mode=29):
    rows=[]
    times=[]
    for i in range(8):
        # Alternate submissions may start at an earlier GPU timestamp.
        t=1000-10*i
        times.extend([t,t+10,t+10,t+40]+[0]*28)
        for j,(kind,flags) in enumerate(((3,0),(5,7 if mode==29 else 11),(5,5 if mode==29 else 13))):
            rows.append(clock.ROW.pack(8700+i,50+i,j,3,kind,8,2,flags,*((8,3,i*2+j) if j else (0,0,0)),32*i))
    return (clock.HEADER.pack(0x31434f54,2,8700,8,mode,1,len(rows),len(times),clock.ADRENO_PERIOD)
            +b"".join(rows)+struct.pack("<256Q",*times))


def change(data,row,word,value):
    buf=bytearray(data)
    struct.pack_into("<I",buf,clock.HEADER.size+clock.ROW.size*row+4*word,value)
    return bytes(buf)


def palette_journal(mode,*,first=8700,version=3):
    rows=[]
    times=[]
    width={15:0,26:0,34:1,35:8,48:1}[mode]
    for i in range(8):
        times.extend([100,110,120,125,155]+[0]*27)
        # 25 eligible loads, an unsupported load, a decode and a raster.
        commands=[(3,{0:2,1:25,8:4}[width],1,width,25,1,100+i),
                  (3,1,1,0,1,0,500+i),(8,16,1,0,1024,64,200+i),(5,5,2,7,8,2,300+i)]
        for j,fields in enumerate(commands):
            rows.append(clock.ROW.pack(first+i,50+i,j,4,*fields,32*i))
    return (clock.HEADER.pack(0x31434f54,version,first,8,mode,1,len(rows),len(times),clock.ADRENO_PERIOD)
            +b"".join(rows)+struct.pack("<256Q",*times))


class ClockTests(unittest.TestCase):
    def test_second_increment_requires_its_real_control_and_selection(self):
        for control,mode in ((47,57),(43,58),(43,59),(43,60),(47,61)):
            self.assertEqual(increment_arms([control,mode]),control)
            self.assertEqual(clock.valid_arms([control,mode]),mode!=61)
            for bad in ([mode],[mode,control],[15,mode],[26,mode],[control,mode,46]):
                with self.assertRaises(ValueError): increment_arms(bad)
            with self.assertRaises(ValueError):
                ordered_live.live_screen(None,None,None,mode,"toca3" if control==47 else "toca2",15 if control==47 else 26)
        base=dict(counters=dict(mode=43),feedback=dict(batches=20,prims=30200,t8h=13,ct32=7),
                  specialized=dict(batches=6,prims=700),decode=dict(jobs=113),upload=dict(joined=0))
        prefix=dict(base,counters=dict(mode=58),prefix=dict(batches=2,prims=16000,sprites=24))
        join=dict(base,counters=dict(mode=59),upload=dict(joined=100))
        inset=dict(base,counters=dict(mode=60),inset=ordered_live.inset_population(9350))
        palette_coverage({43:base,58:prefix,59:join,60:inset})
        for tag,arm in ((58,prefix),(59,join),(60,inset)):
            for key in ("feedback","specialized","decode"):
                with self.assertRaises(ValueError):
                    palette_coverage({43:base,tag:dict(arm,**{key:{}})})
            with self.assertRaises(ValueError): palette_coverage({26:base,tag:arm})
        for key,value in (("batches",8),("prims",30201)):
            bad=dict(prefix,prefix=dict(prefix["prefix"],**{key:value}))
            with self.assertRaises(ValueError): palette_coverage({43:base,58:bad})
        tour=dict(counters=dict(mode=47),upload=dict(joined=0),ring=dict(deferred=0),
                  **ordered_live.TOUR_COVERAGE[5480])
        faster=dict(tour,counters=dict(mode=57),upload=dict(joined=19673))
        palette_coverage({47:tour,57:faster})
        for key in ("ring","prefix","tour","upload"):
            bad=dict(faster,**{key:{"joined":0} if key=="upload" else {}})
            with self.assertRaises(ValueError): palette_coverage({47:tour,57:bad})
        with self.assertRaises(ValueError): palette_coverage({15:tour,57:faster})

    def test_feedback_prefix_reuses_promotions_instead_of_adding_them(self):
        def raw(mode,version=17):
            rows=[]
            for i,n in enumerate((7932,7971,7956,7979,8013,7975,7952,7994)):
                for j,(count,flags) in enumerate(((n,25 if mode==58 else 21),(97,23),(24,7))):
                    rows.append(clock.ROW.pack(9384+i,77+i,j,3,5,12,1,flags,count,2,i*10+j,32*i))
            return (clock.HEADER.pack(0x31434f54,version,9384,8,mode,1,len(rows),256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*range(1,257)))
        a=clock.decode(raw(43),9384,43)
        data=raw(58)
        b=clock.decode(data,9384,58)
        with self.assertRaises(ValueError): clock.matched(a,b)
        with self.assertRaises(ValueError): clock.decode(raw(58,16),9384,58)
        with patch.dict(clock.FEEDBACK_DESCRIPTORS,{9384:a["descriptors"]}), \
                patch.dict(clock.FEEDBACK_INCREMENT_DESCRIPTORS[58],{9384:b["descriptors"]}):
            self.assertEqual(clock.matched(a,b)["feedback -> prefix"]["prims"],63772)
            self.assertEqual(clock.matched(b,a)["feedback -> feedback"]["commands"],8)
            for row,word,value in ((0,7,21),(0,7,27),(1,7,27),(1,7,7),(2,7,3),(0,10,1),(3,9,3)):
                with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(data,row,word,value),9384,58))
            with self.assertRaises(ValueError): clock.matched(dict(a,mode=26),b)

    def test_inset_keeps_every_feedback_promotion_and_the_original_inset_selection(self):
        def raw(mode):
            rows=[]
            for i in range(8):
                for j in range(8):
                    flags=(23 if j==0 else 6 if j==7 or mode==43 else 10)
                    n=7900 if not j else 75 if (i,j)==(0,1) else 82
                    rows.append(clock.ROW.pack(9350+i,50+i,j,8,5,12,1,flags,n,2,100+i*10+j,32*i))
            return (clock.HEADER.pack(0x31434f54,18,9350,8,mode,1,len(rows),256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*range(1,257)))
        a=clock.decode(raw(43),9350,43)
        data=raw(60)
        b=clock.decode(data,9350,60)
        bridge={"43":[dict(field=r["field"],serial=r["serial"],index=r["index"],prims=r["prims"],
                           signature=r["signature"],setups=2,flags=23 if not r["index"] else 6) for r in a["draws"]]}
        with patch.dict(clock.FEEDBACK_DESCRIPTORS,{9350:a["descriptors"]}), \
                patch.dict(clock.FEEDBACK_INCREMENT_DESCRIPTORS[60],{9350:b["descriptors"]}), \
                patch.dict(clock.INSET_ONLY,{9350:b["feedback_workload"]}):
            self.assertEqual(match_increment(bridge,a,b),64)
            self.assertEqual(clock.matched(b,a)["inset -> fallback"]["commands"],48)
            with self.assertRaises(ValueError): clock.matched(dict(a,mode=26),b)
            for bad in (change(data,0,7,6),change(data,1,7,6),change(data,3,10,9),
                        change(change(data,2,7,6),7,7,10)):
                altered=clock.decode(bad,9350,60)
                with patch.dict(clock.FEEDBACK_INCREMENT_DESCRIPTORS[60],{9350:altered["descriptors"]}):
                    with self.assertRaises(ValueError): match_increment(bridge,a,altered)

    def test_feedback_upload_renumbers_only_after_verified_adjacent_merges(self):
        def raw(mode):
            rows=[]
            table=bytearray()
            for i in range(8):
                commands=[(5,12,1,7,500,2,100+i)]
                for j in range(2):
                    if not j or mode==43:
                        n=2 if mode==59 else 1
                        commands.append((0,n,1,1,n,n,len(table)//4))
                    table.extend(struct.pack("<19I",j*4,1,0,0,0,8,0,64,100+j,0,32,j if mode==59 else 0,
                                             0,0,1,0,i+1,160+j*16,64))
                commands.append((5,8,1,23,7994,3,121+i))
                for j,command in enumerate(commands):
                    rows.append(clock.ROW.pack(9384+i,77+i,j,len(commands),*command,32*i))
            return (clock.HEADER.pack(0x31434f54,17,9384,8,mode,1,len(rows),256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*range(1,257))+table)
        a=clock.decode(raw(43),9384,43)
        data=raw(59)
        b=clock.decode(data,9384,59)
        bridge={"43":[dict(field=9384+i,serial=77+i,index=j,flags=flags,prims=n,setups=k,signature=key+i)
                      for i in range(8) for j,flags,n,k,key in ((0,7,500,2,100),(3,23,7994,3,121))]}
        with self.assertRaises(ValueError): match_increment(bridge,a,b)
        with patch.dict(clock.FEEDBACK_DESCRIPTORS,{9384:a["descriptors"]}), \
                patch.dict(clock.FEEDBACK_INCREMENT_DESCRIPTORS[59],{9384:b["descriptors"]}):
            self.assertEqual(match_increment(bridge,a,b),16)
            for base,trial in ((dict(a,upload_positions=[(77,0),*a["upload_positions"][1:]]),b),
                               (a,dict(b,upload_positions=[(77,0),*b["upload_positions"][1:]])),
                               (a,dict(b,draws=[dict(b["draws"][0],index=1),*b["draws"][1:]])),
                               (a,dict(b,draws=[*b["draws"][:-1],dict(b["draws"][-1],index=3)]))):
                with self.assertRaises(ValueError): match_increment(bridge,base,trial)
            # Also check the underlying physical comparison with the altered
            # descriptor whitelisted. The pinned digest is an additional gate.
            wrong=bytearray(data)
            struct.pack_into("<I",wrong,len(data)-44,102)
            for buf in (wrong,change(data,2,7,21),change(data,2,7,7),change(data,0,10,102)):
                altered=clock.decode(buf,9384,59)
                with patch.dict(clock.FEEDBACK_INCREMENT_DESCRIPTORS[59],{9384:altered["descriptors"]}):
                    with self.assertRaises(ValueError): match_increment(bridge,a,altered)

    def test_feedback_upload_coverage_binds_the_capture_to_the_arm(self):
        upload=dict(commands=15348,records=26536,pixels=73823616,squares=1156016,joined=9568,linear=0,wraps=0)
        row=dict(counters=dict(mode=59),feedback=dict(batches=165,prims=386415,t8h=104,ct32=61),upload=upload)
        ordered_live.feedback_coverage(row,"turn")
        for key in upload:
            with self.assertRaises(ValueError):
                ordered_live.feedback_coverage(dict(row,upload=dict(upload,**{key:upload[key]+1})),"turn")
        with self.assertRaises(ValueError): ordered_live.feedback_coverage(row,"original")
        with self.assertRaises(ValueError): ordered_live.feedback_coverage(dict(row,counters=dict(mode=43)),"turn")

    def test_tour_upload_preserves_mixed_and_plain_physical_inputs(self):
        def raw(mode,version=16):
            rows=[]
            uploads=bytearray()
            for i,(size,_,count) in enumerate(zip(*clock.TOUR_POPULATION[5534])):
                commands=[]
                for j in range(2):
                    if j==0 or mode==47:
                        n=2 if mode==57 else 1
                        commands.append((0,n,1,1,n,n,len(uploads)//4))
                    uploads.extend(struct.pack("<19I",j*4,1,0,0,0,8,0,64,100+j,0,32,j if mode==57 else 0,
                                               0,0,1,0,1,160+j*16,64))
                commands.extend(((5,12,1,25+i%2*2,size,5,222+i),(5,8,1,11-i%2*2,count,3,121+i)))
                for j,command in enumerate(commands):
                    rows.append(clock.ROW.pack(5534+i,77+i,j,len(commands),*command,32*i))
            return (clock.HEADER.pack(0x31434f54,version,5534,8,mode,1,len(rows),256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*range(1,257))+uploads)
        a=clock.decode(raw(47),5534,47)
        data=raw(57)
        b=clock.decode(data,5534,57)
        with self.assertRaises(ValueError): clock.matched(a,b)
        with self.assertRaises(ValueError): clock.decode(raw(57,15),5534,57)
        with patch.dict(clock.TOUR_DESCRIPTORS,{5534:a["descriptors"]}), \
                patch.dict(clock.TOUR_UPLOAD_DESCRIPTORS,{5534:b["descriptors"]}):
            self.assertEqual(clock.tour_upload_dispatch({47:a,57:b},5534)["matched"]["upload -> upload"]["removed"],8)
            for row,word,value in ((1,7,27),(1,7,9),(2,7,7),(2,8,486),(0,10,7),(2,10,150)):
                with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(data,row,word,value),5534,57))
            altered=bytearray(data)
            struct.pack_into("<I",altered,len(data)-44,102)
            with self.assertRaises(ValueError): clock.matched(a,clock.decode(altered,5534,57))
            for bad in (dict(a,mode=15),dict(a,version=8),dict(a,first=5480)):
                with self.assertRaises(ValueError): clock.matched(bad,b)

    def test_raw_identity_requires_exact_draws_and_physical_mip(self):
        sizes=(48,45,48,41,43,42,41,46)
        def replay(arm):
            rows=[]
            for i,n in enumerate(sizes):
                for j in range(158):
                    flags=(10 if arm==62 else 6) if j==157 else 0
                    rows.append(clock.ROW.pack(8700+i,5+i,j,158,5,1024,2,flags,n,8,50+i,160*i))
            return (clock.HEADER.pack(0x31434f54,21,8700,8,arm,1,len(rows),1280,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<1280Q",*list(range(1,1281))))
        self.assertEqual(ordered_sprite.device_suite(62),21)
        self.assertFalse(clock.matched_suite(62,15))
        a=clock.decode(replay(26),8700,26)
        buf=replay(62)
        b=clock.decode(buf,8700,62)
        with self.assertRaises(ValueError): clock.matched(a,b)
        with patch.object(clock,"RAW_DESCRIPTORS",(a["descriptors"],b["descriptors"])):
            self.assertEqual(clock.raw_dispatch({26:a,62:b},8700)["matched"]["fallback -> raw"]["prims"],sum(sizes))
            self.assertEqual(clock.matched(b,a)["raw -> fallback"]["commands"],8)
            for r,k,v in ((157,7,8),(157,7,6),(157,6,3),(315,8,65),(0,7,1),(0,10,99)):
                with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(buf,r,k,v),8700,62))
            for bad in (dict(a,mode=34),dict(a,version=20),dict(a,first=9350)):
                with self.assertRaises(ValueError): clock.matched(bad,b)

    def test_dual_needs_exact_physical_t8_clocks(self):
        sizes=(551,560,563,562,560,578,571,570)
        def replay(arm):
            rows=[]
            for i,n in enumerate(sizes):
                for j in range(88):
                    flags=(11 if arm==63 else 7) if j==87 else 0
                    rows.append(clock.ROW.pack(8700+i,5+i,j,88,5,1024,3,flags,n,23,100+i,96*i))
            return (clock.HEADER.pack(0x31434f54,22,8700,8,arm,1,len(rows),768,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<768Q",*range(1,769)))
        self.assertEqual(ordered_sprite.device_suite(63),22)
        self.assertFalse(clock.matched_suite(63,21))
        a=clock.decode(replay(26),8700,26)
        buf=replay(63)
        b=clock.decode(buf,8700,63)
        with self.assertRaises(ValueError): clock.matched(a,b)
        with patch.object(clock,"DUAL_DESCRIPTORS",(a["descriptors"],b["descriptors"])):
            self.assertEqual(clock.dual_dispatch({26:a,63:b},8700)["matched"]["general -> dual"]["prims"],sum(sizes))
            self.assertEqual(clock.matched(b,a)["dual -> general"]["commands"],8)
            for r,k,v in ((87,7,9),(87,7,7),(87,6,2),(87,9,24),(87,10,101),(175,8,563),(0,7,1),(0,10,99)):
                with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(buf,r,k,v),8700,63))
            for bad in (dict(a,mode=34),dict(a,version=21),dict(a,first=9350)):
                with self.assertRaises(ValueError): clock.matched(bad,b)
            with self.assertRaises(ValueError): clock.dual_dispatch({26:b,63:a},8700)

    def test_worker_journals_follow_source_sequence(self):
        for n in (12,551):
            expected=[(8700,701,87,3344832990,n,int(n>=16)),(8701,702,87,123,562,1)]
            a,b=[" ".join(map(str,row)) for row in expected]
            def verify(rows): check_workers("\n".join(rows),expected,1+int(n>=16),int(n<16))
            verify([a,b])
            for rows in ([a],[b,a],[b,b],[a,b,b],[a,b[:-1]+"0"],[a,b.replace("123","124")],
                         ["0 1 318 2980751485 1361 1",a,b]):
                with self.assertRaises(ValueError): verify(rows)

    def test_decoded_overlay_requires_one_complete_dispatch_per_field(self):
        for first,control,mode,total in ((8700,26,55,2186),(5480,15,56,1548),(6100,15,56,919)):
            def raw(arm,version=14):
                rows=[]
                for i in range(8):
                    count=total//8+int(i<total%8)
                    rows.append(clock.ROW.pack(first+i,31+i,0,2,5,1024,4,10 if arm==mode else 6,
                                               count,4,50+i,32*i))
                    rows.append(clock.ROW.pack(first+i,31+i,1,2,5,16,1,0,4,1,12+i,32*i))
                return (clock.HEADER.pack(0x31434f54,version,first,8,arm,1,16,256,clock.ADRENO_PERIOD)
                        +b"".join(rows)+struct.pack("<256Q",*([130,161,188]+[0]*29)*8))
            buf=raw(mode)
            a,b=clock.decode(raw(control),first,control),clock.decode(buf,first,mode)
            self.assertTrue(clock.valid_arms([control,mode]))
            with self.assertRaises(ValueError): clock.matched(a,b)
            with self.assertRaises(ValueError): clock.decode(raw(mode,13),first,mode)
            for k,v in ((5,512),(6,2),(7,8),(7,11),(8,64),(9,1)):
                with self.assertRaises(ValueError): clock.decode(change(buf,0,k,v),first,mode)
            with patch.object(clock,"OVERLAY_DESCRIPTORS",{first:(a["descriptors"],b["descriptors"])}):
                join=clock.overlay_dispatch({control:a,mode:b},first)["matched"]["fallback -> overlay"]
                self.assertEqual((join["commands"],join["prims"]),(8,total))
                for r,k,v in ((0,7,6),(2,9,3),(1,10,99),(1,7,1),(14,8,91)):
                    with self.assertRaises(ValueError):
                        clock.matched(a,clock.decode(change(buf,r,k,v),first,mode))
                with self.assertRaises(ValueError): clock.matched(dict(a,mode=34),b)
                with self.assertRaises(ValueError): clock.matched(a,dict(b,draws=b["draws"][1:]))

    def test_inset_requires_exact_offscreen_mip_dispatches(self):
        for first,control,mode,n,total in ((8700,26,53,6,8049),(5480,15,54,5,6894),(6100,15,54,5,4677)):
            def raw(arm,window=first,version=13):
                rows=[]
                for i in range(8):
                    for j in range(n):
                        prims=total//(8*n)+int(i*n+j<total%(8*n))
                        rows.append(clock.ROW.pack(window+i,31+i,j,n+1,5,256,1,10 if arm==mode else 6,
                                                   prims,4,50+i*n+j,32*i))
                    rows.append(clock.ROW.pack(window+i,31+i,n,n+1,5,16,1,0,4,1,12+i,32*i))
                return (clock.HEADER.pack(0x31434f54,version,window,8,arm,1,len(rows),256,clock.ADRENO_PERIOD)
                        +b"".join(rows)+struct.pack("<256Q",*list(range(100,356))))
            buf=raw(mode)
            a,b=clock.decode(raw(control),first,control),clock.decode(buf,first,mode)
            self.assertTrue(clock.valid_arms([control,mode]))
            with self.assertRaises(ValueError): clock.matched(a,b)
            with self.assertRaises(ValueError): clock.decode(raw(mode,version=12),first,mode)
            with self.assertRaises(ValueError): clock.decode(raw(mode,9350),9350,mode)
            for k,v in ((5,257),(6,2),(7,8),(7,11),(9,0)):
                with self.assertRaises(ValueError): clock.decode(change(buf,0,k,v),first,mode)
            with patch.object(clock,"INSET_DESCRIPTORS",{first:(a["descriptors"],b["descriptors"])}):
                change_set=clock.inset_dispatch({control:a,mode:b},first)["matched"]["fallback -> inset"]
                self.assertEqual((change_set["commands"],change_set["prims"]),(8*n,total))
                with self.assertRaises(ValueError): clock.inset_dispatch({control:a,mode:b},6115)
                for r,k,v in ((0,7,6),(1,9,3),(n,10,99),(n,7,10),(2,8,19)):
                    with self.assertRaises(ValueError):
                        clock.matched(a,clock.decode(change(buf,r,k,v),first,mode))
                with self.assertRaises(ValueError): clock.matched(dict(a,mode=34),b)
                with self.assertRaises(ValueError): clock.matched(a,dict(b,draws=b["draws"][1:]))

    def test_ct16_lanes_need_both_matched_passes_every_field(self):
        for first,control,mode in ((8700,26,51),(5480,15,52),(6100,15,52)):
            def raw(arm,version=12):
                rows=[]
                for i in range(8):
                    for j,n in enumerate((24,64) if first==8700 else (28,32)):
                        rows.append(clock.ROW.pack(first+i,31+i,j,3,5,1024,2+2*j,8 if arm==mode else 0,
                                                   n,2 if n==64 else 1,70+i*2+j,32*i))
                    rows.append(clock.ROW.pack(first+i,31+i,2,3,5,64,1,0,4,1,30+i,32*i))
                return (clock.HEADER.pack(0x31434f54,version,first,8,arm,1,24,256,clock.ADRENO_PERIOD)
                        +b"".join(rows)+struct.pack("<256Q",*([130,161,188,195]+[0]*28)*8))
            buf=raw(mode)
            a,b=clock.decode(raw(control),first,control),clock.decode(buf,first,mode)
            with self.assertRaises(ValueError): clock.matched(a,b)
            with self.assertRaises(ValueError): clock.decode(raw(mode,11),first,mode)
            with patch.object(clock,"LANE_DESCRIPTORS",{first:(a["descriptors"],b["descriptors"])}):
                self.assertEqual(clock.matched(a,b)["fallback -> lanes"]["commands"],16)
                self.assertEqual(clock.matched(b,a)["lanes -> fallback"]["commands"],16)
                for r,k,v in ((0,6,4),(1,5,512),(5,7,8),(3,7,0),(7,7,10),(10,8,20),(11,10,91),(22,9,3)):
                    with self.subTest(first=first,row=r,word=k),self.assertRaises(ValueError):
                        clock.matched(a,clock.decode(change(buf,r,k,v),first,mode))
                with self.assertRaises(ValueError): clock.matched(a,dict(b,draws=b["draws"][1:]))

    def test_world_columns_are_one_raw_fallback_per_field(self):
        def raw(mode,first,version=11):
            rows=[]
            n=32 if first==6115 else 16
            for i,sig in enumerate(clock.COLUMN_SIGNATURES[first]):
                rows.append(clock.ROW.pack(first+i,31+i,0,2,5,1024,4,8 if mode==50 else 0,n,n//16,sig,32*i))
                rows.append(clock.ROW.pack(first+i,31+i,1,2,5,80,1,7,320,31,9+i,32*i))
            return (clock.HEADER.pack(0x31434f54,version,first,8,mode,1,16,256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*([130,161,188]+[0]*29)*8))
        for first in (5480,6100,6115):
            a=clock.decode(raw(15,first),first,15)
            data=raw(50,first)
            b=clock.decode(data,first,50)
            self.assertTrue(clock.valid_arms([15,50]))
            self.assertFalse(clock.valid_arms([26,50]))
            with self.assertRaises(ValueError): clock.decode(raw(50,first,10),first,50)
            for word,value in ((5,512),(6,3),(7,9),(7,10),(8,31),(9,3),(10,1)):
                with self.subTest(first=first,word=word,value=value),self.assertRaises(ValueError):
                    clock.decode(change(data,6,word,value),first,50)
            with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(data,6,7,0),first,50))
            with self.assertRaises(ValueError): clock.matched(dict(a,mode=26),b)
            with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(data,1,10,5),first,50))
            with self.assertRaises(ValueError): clock.matched(a,clock.decode(change(data,1,7,3),first,50))
            self.assertEqual(clock.matched(a,b)["fallback -> columns"]["prims"],256 if first==6115 else 128)
            self.assertEqual(clock.matched(b,a)["columns -> fallback"]["commands"],8)
            with self.assertRaises(ValueError): clock.column_dispatch({15:a,50:b},first)

    def test_sweep_requires_every_original_clear_and_unchanged_neighbors(self):
        def raw(mode,first=8700,version=10):
            rows=[]
            for i in range(8):
                rows.append(clock.ROW.pack(first+i,31+i,0,2,5,1024,4,9 if mode==49 else 5,16,16,112+i,32*i))
                rows.append(clock.ROW.pack(first+i,31+i,1,2,5,80,1,7,320,31,9+i,32*i))
            return (clock.HEADER.pack(0x31434f54,version,first,8,mode,1,16,256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*([130,161,188]+[0]*29)*8))
        a=clock.decode(raw(26),8700,26)
        buf=raw(49)
        b=clock.decode(buf,8700,49)
        self.assertTrue(clock.valid_arms([26,49]))
        self.assertFalse(clock.valid_arms([34,49]))
        with self.assertRaises(ValueError): clock.matched(a,b)
        with self.assertRaises(ValueError): clock.decode(raw(49,version=9),8700,49)
        with self.assertRaises(ValueError): clock.decode(raw(49,9350),9350,49)
        for word,value in ((5,1023),(6,3),(7,8),(7,11),(8,17),(9,15)):
            with self.subTest(word=word,value=value),self.assertRaises(ValueError):
                clock.decode(change(buf,6,word,value),8700,49)
        with patch.object(clock,"SWEEP_DESCRIPTORS",{26:a["descriptors"],49:b["descriptors"]}):
            self.assertEqual(clock.matched(a,b)["general -> sweep"]["prims"],128)
            self.assertEqual(clock.matched(b,a)["sweep -> general"]["commands"],8)
            for row,word,value in ((0,7,5),(2,10,13),(3,7,3),(1,8,319),(15,10,12)):
                with self.assertRaises(ValueError):
                    clock.matched(a,clock.decode(change(buf,row,word,value),8700,49))
            with self.assertRaises(ValueError): clock.matched(dict(a,mode=34),b)

    def test_sweep_does_not_change_decode_or_base_selection(self):
        control=dict(counters=dict(mode=26),upload=dict(joined=0),decode=dict(jobs=10,words=8192),
                     specialized=dict(batches=1,prims=115),batches=dict(eligible=5,selected=140),
                     sweep_test=dict(pages=0,comparisons=3))
        candidate=dict(control,counters=dict(mode=49),sweep=dict(batches=1,prims=6,pages=36),
                       sweep_test=dict(pages=36,comparisons=3))
        palette_coverage({26:control,49:candidate})
        for key,field in (("specialized","prims"),("batches","selected"),("decode","jobs"),("decode","words"),
                          ("upload","joined"),("sweep_test","pages"),("sweep_test","comparisons")):
            bad=dict(candidate,**{key:dict(candidate[key],**{field:candidate[key][field]+1})})
            with self.assertRaises(ValueError): palette_coverage({26:control,49:bad})
        with self.assertRaises(ValueError): palette_coverage({34:control,49:candidate})

    def test_world_tour_palette_keeps_fallback_decode_and_slot_signatures(self):
        def raw(mode,first=5480,version=9): return palette_journal(mode,first=first,version=version)
        a=clock.decode(raw(15),5480,15)
        data=raw(48)
        b=clock.decode(data,5480,48)
        self.assertEqual(clock.matched(a,b)["load_clut -> load_clut"]["loads"],208)
        self.assertEqual(clock.matched(b,a)["mobile -> mobile"]["prims"],64)
        self.assertEqual(b["groups"]["load_clut"]["workgroups"],208)
        self.assertEqual(b["groups"]["load_clut"]["eligible"],200)
        with self.assertRaises(ValueError): clock.clut_dispatch({15:a,48:b},5480)
        for row,part,value in ((0,5,24),(0,7,0),(0,10,101),(1,9,1),(1,7,1),(1,10,504),
                               (2,9,63),(2,10,201),(3,7,6),(3,10,0)):
            with self.subTest(row=row,part=part),self.assertRaises(ValueError):
                clock.matched(a,clock.decode(change(data,row,part,value),5480,48))
        with self.assertRaises(ValueError): clock.decode(raw(48,version=8),5480,48)
        with self.assertRaises(ValueError): clock.decode(raw(48,8700),8700,48)
        with self.assertRaises(ValueError): clock.matched(clock.decode(raw(26),5480,26),b)

    def test_world_tour_palette_inherits_after_wrap_without_deferring(self):
        base=dict(counters=dict(mode=15),ring=dict(loads=10291,cuts=5,deferred=0),upload=dict(joined=0),
                  inherit=dict(loads=4101,groups=0,partial=4099))
        trial=dict(base,counters=dict(mode=48),palette=dict(width=1,loads=10287,groups=10287,fallback=4),
                   inherit=dict(base["inherit"],groups=4101))
        palette_coverage({15:base,48:trial})
        for group,key in (("ring","deferred"),("ring","cuts"),("upload","joined"),("palette","fallback"),
                          ("inherit","groups"),("inherit","partial")):
            bad=dict(trial,**{group:dict(trial[group],**{key:trial[group][key]+1})})
            with self.assertRaises(ValueError): palette_coverage({15:base,48:bad})

    def test_tour_keeps_both_physical_tables_and_orders(self):
        def raw(mode,first=5534,version=8):
            rows=[]
            times=[]
            uploads=bytearray()
            sizes=(6815,6826,6817,6772,6851,6530,6446,6082)
            for i,n in enumerate(sizes):
                table=i%2
                head=25+2*table if mode==47 else 6*table
                ordinary=9+2*(1-table) if mode==47 else 1+6*(1-table)
                count=(485,477,483,510,488,487,487,445)[i]
                commands=((0,1,1,1,1,1,len(uploads)//4),(5,12,1,head,n,5,222+i),
                          (5,8,1,ordinary,count,3,121+i),(5,1,1,1,128,1,50+i))
                uploads.extend(struct.pack("<19I",0,1,0,0,0,8,0,64,100,0,32,0,0,0,1,0,1,152,64))
                for j,command in enumerate(commands):
                    rows.append(clock.ROW.pack(first+i,117+i,j,4,*command,32*i))
                times.extend([100,110,130,140,200]+[0]*27)
            return (clock.HEADER.pack(0x31434f54,version,first,8,mode,1,32,256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*times)+uploads)
        a=clock.decode(raw(15),5534,15)
        data=raw(47)
        def trial(buf): return clock.decode(buf,5534,47)
        b=trial(data)
        self.assertEqual(clock.matched(a,b)["fallback -> prefix"]["prims"],53139)
        self.assertEqual(clock.matched(b,a)["tour -> mobile"]["prims"],3862)
        self.assertEqual(b["groups"]["tour"]["tables"],4)
        self.assertEqual(b["groups"]["prefix"]["tables"],4)
        for row,word,value in ((1,7,0),(1,7,9),(1,7,21),(1,7,24),(1,7,27),(1,8,64),(1,9,1),
                               (1,9,4),(1,10,223),(2,7,7),(2,7,27),(2,7,9),(2,8,64),(2,5,12),
                               (2,9,4),(2,10,201),(3,7,9),(5,7,6)):
            with self.subTest(row=row,word=word,value=value),self.assertRaises(ValueError):
                clock.matched(a,trial(change(data,row,word,value)))
        # A complete, well-formed clock for another scene is not the fixed PGS1 workload.
        with self.assertRaises(ValueError): clock.tour_dispatch({15:a,47:b},5534)
        with self.assertRaises(ValueError): trial(raw(47,version=7))
        with self.assertRaises(ValueError): clock.decode(raw(47,8700),8700,47)
        with self.assertRaises(ValueError): clock.decode(raw(26),5534,26)
        with self.assertRaises(ValueError): clock.matched(a,trial(data[:-4]+struct.pack("<I",72)))
        for i in range(8): data=change(data,4*i+1,7,6*(i%2))
        with self.assertRaises(ValueError): clock.matched(a,trial(data))

    def test_tour_eligibility_independent_of_candidate_path(self):
        sprite=["3a3a/89200/0/0/0/0/1/1",1,2,12]
        tri=["6b43/5044206/0/13/0/0/0/1",0,65,123]
        plain=dict(field=5534,serial=1,index=5,signature=160,fb=0,z=49,prims=65,head=0,
                   triangles=65,invalid=0,path="mobile",table=0,materials=[tri])
        prefix=dict(plain,path="fallback",index=3,prims=67,head=2,materials=[sprite,tri])
        expected=dict(prefix=dict(batches=1,prims=67,sprites=2),tour=dict(batches=1,prims=65))
        def check(a,b):
            return tour_join(dict(batches=a),dict(batches=b),expected)
        before=[prefix,plain]
        after=[dict(prefix,path="prefix"),dict(plain,path="tour")]
        self.assertEqual(check(before,after)["rasters"],2)
        for bad in (dict(head=1),dict(invalid=1),dict(triangles=64),dict(z=48),
                    dict(materials=[[sprite[0],0,2,12],tri])):
            with self.assertRaises(ValueError):
                check([dict(prefix,**bad),plain],[dict(after[0],**bad),after[1]])
        for bad in (dict(index=6),dict(signature=159),dict(path="mobile"),dict(table=1)):
            with self.assertRaises(ValueError): check(before,[after[0],dict(after[1],**bad)])

    def test_tour_changes_only_one_micro_selector_and_one_promotion(self):
        base=dict(counters=dict(mode=15),batches=dict(eligible=40,texture=6,selected=1003,prims=1900),
                  upload=dict(joined=0),ring=dict(deferred=0),prefix_test=dict(sprites=0,invalid=0),
                  tour_test=dict(samples=257,comparisons=3,selected=0,invalid=0))
        trial=dict(base,counters=dict(mode=47),batches=dict(base["batches"],eligible=41,texture=5,selected=1259),
                   prefix=dict(batches=1,prims=256,sprites=128),prefix_test=dict(sprites=128,invalid=0),
                   tour=dict(batches=1,prims=65),tour_test=dict(base["tour_test"],selected=65))
        palette_coverage({15:base,47:trial})
        for group,key in (("tour_test","samples"),("tour_test","comparisons"),("tour_test","selected"),
                          ("prefix_test","sprites"),("ring","deferred"),("upload","joined"),("batches","selected")):
            bad=dict(trial,**{group:dict(trial[group],**{key:trial[group][key]+1})})
            with self.assertRaises(ValueError): palette_coverage({15:base,47:bad})

    def test_prefix_turn_order_and_exact_geometry(self):
        population=(7932,7971,7956,7979,8013,7975,7952,7994)
        def raw(mode,first,version=7):
            rows=[]
            times=[]
            for i,n in enumerate(population):
                table=i%2
                flags=25+2*table if mode==46 and first==9384 else 6*table
                rows.append(clock.ROW.pack(first+i,100+i,0,1,5,8,2,flags,n,1233,i*13,32*i))
                times.extend([100,120]+[0]*30)
            return (clock.HEADER.pack(0x31434f54,version,first,8,mode,1,8,256,clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*times))
        self.assertTrue(clock.valid_arms([26,46]))
        for first in (8700,9350,9384,9430):
            a=clock.decode(raw(26,first),first,26)
            data=raw(46,first)
            b=clock.decode(data,first,46)
            if first==9384:
                self.assertEqual(clock.matched(a,b)["fallback -> prefix"]["prims"],63772)
                self.assertEqual(clock.matched(b,a)["prefix -> fallback"]["commands"],8)
                for word,value in ((7,0),(7,9),(7,17),(7,21),(7,24),(7,27),(8,64),(8,7931),
                                   (9,1),(9,1232),(10,22)):
                    with self.subTest(word=word,value=value),self.assertRaises(ValueError):
                        clock.matched(a,clock.decode(change(data,0,word,value),first,46))
            else:
                self.assertEqual(clock.matched(a,b)["fallback -> fallback"]["commands"],8)
                with self.assertRaises(ValueError):
                    clock.matched(a,clock.decode(change(data,0,7,25),first,46))
        with self.assertRaises(ValueError): clock.decode(raw(46,6100),6100,46)
        with self.assertRaises(ValueError): clock.decode(raw(46,9384,6),9384,46)
        with self.assertRaises(ValueError): clock.decode(change(raw(26,9384),0,7,25),9384,26)

    def test_prefix_coverage_retains_negative_cases_and_work(self):
        base=dict(counters=dict(mode=26),batches=dict(eligible=34,texture=6,selected=743,prims=1640),
                  upload=dict(joined=0),specialized=dict(batches=3,prims=6),
                  prefix_test=dict(samples=16640,comparisons=2,words=1048576,sprites=0,invalid=0))
        b=dict(base,counters=dict(mode=46),batches=dict(base["batches"],eligible=35,texture=5,selected=999),
               prefix=dict(batches=1,prims=256,sprites=128),prefix_test=dict(base["prefix_test"],sprites=128))
        palette_coverage({26:base,46:b})
        for k in ("comparisons","samples","sprites","invalid"):
            bad=dict(b,prefix_test=dict(b["prefix_test"],**{k:b["prefix_test"][k]+1}))
            with self.assertRaises(ValueError): palette_coverage({26:base,46:bad})
        for k in ("eligible","texture","selected"):
            bad=dict(b,batches=dict(b["batches"],**{k:b["batches"][k]+1}))
            with self.assertRaises(ValueError): palette_coverage({26:base,46:bad})
        with self.assertRaises(ValueError): palette_coverage({15:base,46:b})
        with self.assertRaises(ValueError): ordered_live.live_screen(None,None,None,46,"toca2",26)

    def test_decoded_feedback_replaces_only_marked_fallback(self):
        for mode,control in clock.FEEDBACK_CONTROL.items():
            def sample(arm,flags,version=6):
                buf=bytearray(palette_journal(34 if control==34 else 26))
                struct.pack_into("<I",buf,4,version)
                struct.pack_into("<I",buf,16,arm)
                return change(buf,3,7,flags)
            for table in (0,1):
                a=clock.decode(sample(control,6*table),8700,control)
                raw=sample(mode,17+table*2+4*(table if control==15 else 1))
                b=clock.decode(raw,8700,mode)
                self.assertEqual(clock.matched(a,b)["fallback -> feedback"]["prims"],8)
                self.assertEqual(clock.matched(b,a)["feedback -> fallback"]["commands"],1)
                for row,word,value in ((3,7,6*table),(3,7,7),(3,7,16),(3,7,25),(3,10,5),
                                       (2,9,65),(0,10,2),(7,7,6),(7,7,3)):
                    with self.subTest(mode=mode,table=table,row=row,value=value),self.assertRaises(ValueError):
                        clock.matched(a,clock.decode(change(raw,row,word,value),8700,mode))
                with self.assertRaises(ValueError): clock.decode(sample(control,23),8700,control)
                with self.assertRaises(ValueError): clock.decode(sample(mode,23,5),8700,mode)
                with self.assertRaises(ValueError): clock.matched(clock.decode(sample(control,7),8700,control),b)

    def test_feedback_must_account_for_every_veto(self):
        base=dict(counters=dict(mode=26),batches=dict(eligible=10,texture=7,selected=65,prims=100),
                  upload=dict(joined=0),specialized=dict(batches=4,prims=20))
        p=dict(batches=2,prims=21,ct32=1,t8h=1)
        candidate=dict(base,counters=dict(mode=43),feedback=p,
                       batches=dict(base["batches"],eligible=12,selected=86,texture=5))
        palette_coverage({26:base,43:candidate})
        for key in ("eligible","texture","selected","prims"):
            b=candidate["batches"].copy()
            b[key]+=1
            with self.assertRaises(ValueError): palette_coverage({26:base,43:dict(candidate,batches=b)})
        with self.assertRaises(ValueError): palette_coverage({34:base,43:candidate})

    def test_upload_joins_preserve_physical_inputs_and_boundaries(self):
        def raw(mode,bp=4,*,source=777,kind=2,version=4,epoch=1,gap=0,declared=128):
            rows=[]
            table=bytearray()
            ticks=[]
            join=mode in clock.UPLOAD_CONTROL
            for f in range(8):
                data=[(0,1,0,0,0,16,0,256,123,0,32,0,0,0,2,0),
                      (bp,1,kind,0,0,16,0,128,source,0,0x80000010,4 if join else 0,0,0,2,0)]
                commands=[]
                for chunk in ([data] if join else [[r] for r in data]):
                    n=sum(r[7]//64 for r in chunk)
                    commands.append((0,n,1,1,len(chunk),n,len(table)//4))
                    for r in chunk:
                        table.extend(struct.pack("<16I",*r))
                        if version==5:
                            info=(1,1100,256) if r is data[0] else (epoch,1116+gap,declared)
                            table.extend(struct.pack("<3I",*info))
                commands.append((5,5,2,7,8,2,300+f))
                for j,fields in enumerate(commands):
                    rows.append(clock.ROW.pack(8700+f,50+f,j,len(commands),*fields,32*f))
                ticks.extend([100,110,120,130]+[0]*28)
            return (clock.HEADER.pack(0x31434f54,version,8700,8,mode,1,len(rows),len(ticks),clock.ADRENO_PERIOD)
                    +b"".join(rows)+struct.pack("<256Q",*ticks)+table)
        for mode,control in clock.UPLOAD_CONTROL.items():
            self.assertTrue(clock.valid_arms([control,mode]))
            a=clock.decode(raw(control),8700,control)
            b=clock.decode(raw(mode),8700,mode)
            for left,right in ((a,b),(b,a)):
                self.assertEqual(clock.matched(left,right)["upload -> upload"]["removed"],8)
            for bp,kind in ((3,2),(4,1),(16384,2)):
                with self.assertRaises(ValueError):
                    clock.matched(clock.decode(raw(control,bp,kind=kind),8700,control),
                                  clock.decode(raw(mode,bp,kind=kind),8700,mode))
            buf=raw(mode)
            for bad in (buf[:-1],buf+b"\0",raw(mode,source=778),change(buf,1,7,3),change(buf,0,10,1),
                        change(buf,0,9,7),change(buf,0,5,5),buf[:-20]+bytes(4)+buf[-16:]):
                with self.assertRaises(ValueError): clock.matched(a,clock.decode(bad,8700,mode))
            def v5(arm,**kwargs): return clock.decode(raw(arm,version=5,**kwargs),8700,arm)
            self.assertEqual(clock.matched(v5(control),v5(mode))["upload -> upload"]["removed"],8)
            # A change in epoch or a hole in the arena is legitimate in A.
            # Even an otherwise identical B may not merge across it.
            for why in (dict(epoch=2),dict(gap=1),dict(declared=256)):
                a=v5(control,**why)
                with self.assertRaises(ValueError): clock.matched(a,v5(mode,**why))
                with self.assertRaises(ValueError): clock.matched(a,v5(mode))
            for why in (dict(epoch=0),dict(declared=112),dict(declared=129)):
                with self.assertRaises(ValueError): v5(control,**why)
            with self.assertRaises(ValueError): clock.matched(v5(15 if control!=15 else 26),v5(mode))

    def test_receipt_requires_consistent_upload_reduction(self):
        text="""[ordered] mode=40 calls=1 accepted=1 format=0 partial=0 unsupported=0 forced=0 kicks=1 culled=0 sent=1 vertices=3 adc=0
[ordered-device] tick=1
[ordered-gpu] batches=3 eligible=3 bounds=0 alias=0 texture=0 selected=10 prims=10
[ordered-shader] lean=1 trusted=1 tile=8 precise=1
[ordered-base] batches=1 prims=8
[ordered-decode] cross_slot=1 jobs=3 words=10
[ordered-upload] commands=8 records=9 pixels=4096 squares=64 linear=1 joined=6 wraps=1
"""
        control=text.replace("mode=40","mode=26").replace("joined=6","joined=0")
        base=ordered_receipt(control,26)
        def check(value): palette_coverage({26:base,40:ordered_receipt(value,40)})
        check(text)
        for key,bad in (("joined=6",0),("joined=6",7),("linear=1",0),("commands=8",10),
                        ("pixels=4096",4097),("squares=64",63),("wraps=1",0),("wraps=1",9),
                        ("records=9",8),("cross_slot=1",2)):
            with self.subTest(key=key,bad=bad),self.assertRaises(ValueError):
                check(text.replace(key,key.split("=")[0]+"="+str(bad)))
        with self.assertRaises(ValueError): check(text.split("[ordered-upload]")[0])
        with self.assertRaises(ValueError): palette_coverage({34:base,40:ordered_receipt(text,40)})

    def test_ct16_replaces_only_nonmobile_unmipped_draws(self):
        for control,mode in ((26,37),(34,38),(15,39)):
            self.assertTrue(clock.valid_arms([control,mode]))
            def sample(arm,key):
                buf=bytearray(palette_journal(34 if control==34 else 26))
                struct.pack_into("<I",buf,16,arm)
                return change(buf,3,7,key)
            a=clock.decode(sample(control,0),8700,control)
            raw=sample(mode,8)
            b=clock.decode(raw,8700,mode)
            self.assertEqual(clock.matched(a,b)["fallback -> sprite16"]["commands"],1)
            self.assertEqual(clock.matched(b,a)["sprite16 -> fallback"]["commands"],1)
            for row,word,value in ((3,7,0),(3,7,9),(3,7,10),(3,10,101),(0,10,401),(2,9,65),(7,7,3)):
                with self.subTest(mode=mode,row=row,word=word,value=value),self.assertRaises(ValueError):
                    clock.matched(a,clock.decode(change(raw,row,word,value),8700,mode))
            with self.assertRaises(ValueError): clock.decode(sample(control,8),8700,control)
        self.assertFalse(clock.valid_arms([26,38]))

    def test_only_palette_width_may_change(self):
        base,one,eight=[clock.decode(palette_journal(m),8700,m) for m in (26,34,35)]
        self.assertEqual(len({r["workload"] for r in (base,one,eight)}),3)
        for a,b in ((base,one),(eight,base),(one,eight)):
            self.assertEqual(clock.matched(a,b)["load_clut -> load_clut"]["loads"],208)
        buf=palette_journal(35)
        for row,word,value in ((0,5,5),(0,7,0),(0,8,26),(0,9,0),(0,10,8),(1,10,2),
                               (2,5,15),(2,9,65),(2,10,6),(3,7,3),(3,7,11),(3,10,8)):
            with self.subTest(row=row,word=word),self.assertRaises(ValueError):
                clock.matched(base,clock.decode(change(buf,row,word,value),8700,35))
        for modes in ([29,31,32,33],[26,34],[26,34,35]):
            self.assertTrue(clock.valid_arms(modes))
        for modes in ([],[26],[35],[34,26],[26,29,34]):
            self.assertFalse(clock.valid_arms(modes))

    def test_only_intact_pass_ticks_and_physical_inputs(self):
        control=clock.decode(journal(),8700,29)
        candidate=clock.decode(journal(32),8700,32)
        self.assertNotEqual(control["descriptors"],candidate["descriptors"])
        self.assertEqual(candidate["groups"]["indexed"]["zero_ticks"],8)
        self.assertAlmostEqual(candidate["ms_per_field"],40*clock.ADRENO_PERIOD/1e6)
        pairs=clock.matched(control,candidate)
        self.assertEqual(pairs["general -> solid"]["after_ticks"],240)
        self.assertEqual(pairs["general -> indexed"]["commands"],8)
        for word,value in ((5,9),(6,3),(7,9),(8,9),(9,4),(10,22)):
            other=clock.decode(change(journal(32),1,word,value),8700,32)
            with self.assertRaises(ValueError): clock.matched(control,other)
        with self.assertRaises(ValueError):
            clock.matched(control,clock.decode(change(journal(),1,7,3),8700,29))

    def test_damaged_commands_and_queries(self):
        data=journal()
        h=clock.HEADER.size
        k=clock.ROW.size
        bad=[b"",data[:-8],data+b"x",data[:h]+data[h+k:h+2*k]+data[h:h+k]+data[h+2*k:],
             data[:h+3*k]+data[h+6*k:],data[:h+24*k+8]+struct.pack("<Q",1100)+data[h+24*k+16:]]
        for row,word,value in ((0,0,8701),(0,1,0),(0,2,1),(0,3,2048),(0,4,10),(0,7,1),
                               (1,7,16),(1,7,15),(1,7,10),(1,8,0),(1,9,10),(2,2,1),
                               (3,1,50),(3,11,0),(4,1,54),(4,0,8702),(6,0,8703)):
            bad.append(change(data,row,word,value))
        for i,buf in enumerate(bad):
            with self.subTest(i=i),self.assertRaises(ValueError): clock.decode(buf,8700,29)
        for period in (1,0,float("nan")):
            with self.assertRaises(ValueError): clock.decode(data,8700,29,period=period)
        with self.assertRaises(ValueError): clock.decode(data,8700,32)
        with self.assertRaises(ValueError): clock.decode(data,5480,29)

    def test_receipt_and_full_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            data=journal(32)
            (path/"ordered-clock.bin").write_bytes(data)
            log=path/"gs-replay.txt"
            line="[ordered-clock] first=8700 inside=1 commands=24 words=256 tick=52.083332062 invalid=0\n"
            log.write_text(line)
            manifest=dict(clock_sha256=sha256(data).hexdigest(),
                          ordered=dict(indexed=dict(prims=64,batches=8),solid=dict(prims=64,batches=8),
                                       batches=dict(eligible=16,selected=128)))
            def read(): return clock.read(path,manifest,8700,32)
            self.assertEqual(len(read()["draws"]),16)
            for content in (line+line,line.replace("256","257"),line.replace("invalid=0","invalid=1")):
                log.write_text(content)
                with self.assertRaises(ValueError): read()
            log.write_text(line)
            for group,key in (("solid","prims"),("indexed","batches"),("batches","selected")):
                manifest["ordered"][group][key]-=1
                with self.assertRaises(ValueError): read()
                manifest["ordered"][group][key]+=1
            (path/"ordered-clock.bin").write_bytes(change(data,1,10,99))
            with self.assertRaises(ValueError): read()


class MixedTests(unittest.TestCase):
    def test_cooled_retry_uses_the_original_pair_once(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            home=Path(tmp)
            root=home/ordered_sprite.REPOS["toca2"]/"local/android"
            prior=root/"interrupted"
            prior.mkdir(parents=True)
            args=SimpleNamespace(mode=55,archive=ordered_sprite.DTM_TILES,after_headless=prior)
            old=dict(game="toca2",archive=args.archive,arms=[26,55],reference="run-20261221-021837",
                     complete=False,pair="paired-gs",clock="original-clock",improved=True)
            (prior/"series.json").write_text(json.dumps(old))
            stack.enter_context(patch.object(ordered_sprite,"HERE",home/"wrc"/"android"))
            stack.enter_context(patch.object(ordered_sprite,"connection"))
            stack.enter_context(patch.object(ordered_sprite,"file_hash",return_value=args.archive))
            stack.enter_context(patch.object(ordered_sprite,"driver_suite",return_value=15))
            stack.enter_context(patch.object(ordered_sprite.time,"strftime",side_effect=["retry","second"]))
            stack.enter_context(patch.object(ordered_sprite,"dtm_gates",return_value=old))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            def start(request):
                self.assertEqual(request.screen,root/old["pair"])
                self.assertTrue(request.cool_retry and request.condition)
                raise InterruptedError
            launch=stack.enter_context(patch.object(ordered_sprite,"run_series",side_effect=start))
            with self.assertRaises(InterruptedError): ordered_sprite.series(args)
            args.after_headless=root/"retry"
            with self.assertRaises(ValueError): ordered_sprite.series(args)
            launch.assert_called_once()

    def test_serial_tile_suites_are_only_for_archived_clocks(self):
        for mode,legacy in zip(range(49,57),(10,11,12,12,13,13,14,14)):
            game="toca2" if mode%2 else "toca3"
            baseline=26 if mode%2 else 15
            with self.subTest(mode=mode),patch.object(ordered_live,"driver_suite",return_value=legacy):
                self.assertTrue(clock.matched_suite(mode,legacy))
                self.assertTrue(clock.matched_suite(mode,15))
                self.assertEqual(clock.matched_suite(mode,19),mode==50)
                self.assertEqual(ordered_sprite.device_suite(mode),19 if mode==50 else 15)
                with self.assertRaisesRegex(ValueError,"serial tile suite"):
                    ordered_live.live_screen(Path("."),None,"a"*64,mode,game,baseline)
        with patch.object(ordered_live,"driver_suite",return_value=15),self.assertRaises(ValueError):
            ordered_live.live_screen(Path("."),None,"a"*64,50,"toca3",15)

    def test_dtm_substitutions_need_own_clock_and_archive(self):
        for mode,handler in ((51,"lane_dispatch"),(53,"inset_dispatch"),(55,"overlay_dispatch"),(62,"raw_dispatch"),
                             (63,"dual_dispatch")):
            with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
                root=Path(tmp)
                folder=root/"trial"
                folder.mkdir()
                common=dict(modes=[0,4,26,mode],stream="run-20261221-034607",apk=ordered_sprite.DTM_APKS[mode])
                clocked=dict(common,sequence=[26,mode],clocks={26:0,mode:1})
                pair=dict(common,noise=1,savings=[1,0,1],median=1,improved=False)
                stack.enter_context(patch.object(ordered_sprite,"screen_audit",side_effect={root/"clock":clocked,
                                                                                         root/"pair":pair}.__getitem__))
                dispatch=dict(first=8700,mode=mode)
                check=stack.enter_context(patch.object(ordered_sprite,handler,return_value=dispatch))
                state=dict(game="toca2",complete=True,arms=[26,mode],archive=common["apk"],reference="run-20261221-021837",
                           clock="clock",pair="pair",clock_dispatch=dispatch,noise=1,savings=pair["savings"],improved=False)
                manifest=folder/"series.json"
                manifest.write_text(json.dumps(state))
                self.assertEqual(ordered_sprite.audit_sweep(folder,mode)["dispatch"],dispatch)
                check.assert_called_once_with(clocked["clocks"],8700)
                for key,value in (("archive",ordered_sprite.WORLD_TILES),("arms",[34,mode]),("clock_dispatch",{}),
                                  ("reference",common["stream"]),("live","unexpected")):
                    manifest.write_text(json.dumps(dict(state,**{key:value})))
                    with self.assertRaises(ValueError): ordered_sprite.audit_sweep(folder,mode)

    def test_sweep_audit_needs_paired_clearance_and_matching_steering(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            root=Path(tmp)
            folder=root/"sweep"
            folder.mkdir()
            live=root/"steering"
            live.mkdir()
            ref="run-20261221-021837"
            common=dict(modes=[0,4,26,49],stream="run-20261221-034607",apk=ordered_sprite.DTM_TILES)
            dispatch=dict(commands=8,prims=128)
            clocked=dict(common,sequence=[26,49],matched={49:{"general -> sweep":dispatch}})
            pair=dict(common,noise=1,savings=[2,2,2],median=2,improved=True)
            stack.enter_context(patch.object(ordered_sprite,"screen_audit",side_effect={root/"clock":clocked,
                                                                                    root/"pair":pair}.__getitem__))
            metrics=dict(timing_pass=False)
            check=stack.enter_context(patch.object(ordered_sprite,"live_audit",return_value=dict(metrics=metrics)))
            state=dict(complete=True,game="toca2",arms=[26,49],archive=common["apk"],reference=ref,
                       clock="clock",pair="pair",clock_dispatch=dispatch,noise=1,savings=pair["savings"],improved=True)
            (folder/"series.json").write_text(json.dumps(state))
            with self.assertRaises(ValueError): ordered_sprite.audit_sweep(folder)
            state.update(live=live.name,comparison=metrics)
            (folder/"series.json").write_text(json.dumps(state))
            for mode in (34,26):
                (live/"series.json").write_text(json.dumps(dict(screen="pair",reference=ref,candidate=49,baseline=mode)))
                if mode==34:
                    with self.assertRaises(ValueError): ordered_sprite.audit_sweep(folder)
                    check.assert_not_called()
                else:
                    self.assertEqual(ordered_sprite.audit_sweep(folder)["metrics"],metrics)
                    check.assert_called_once_with(live)
            rejected=root/"rejected"
            rejected.mkdir()
            pair.update(improved=False,savings=[-1,2,2])
            state.update(improved=False,savings=pair["savings"])
            (rejected/"series.json").write_text(json.dumps(state))
            with self.assertRaises(ValueError): ordered_sprite.audit_sweep(rejected)
            del state["live"],state["comparison"]
            (rejected/"series.json").write_text(json.dumps(state))
            self.assertNotIn("metrics",ordered_sprite.audit_sweep(rejected))
            check.assert_called_once_with(live)

    def test_tour_clocks_share_road_and_restore_finish_before_timing(self):
        for candidate,passed in ((m,p) for m in (47,48,50,52,54,56,57) for p in (False,True)):
            with self.subTest(candidate=candidate,passed=passed),tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
                baseline=47 if candidate==57 else 15
                root=Path(tmp)/ordered_sprite.REPOS["toca3"]/"local/android"
                joint=root/"joint-efu-20261221-063228"
                joint.mkdir(parents=True)
                steering="run-20261221-063549"
                (joint/"checked.json").write_text(json.dumps(dict(road="a",finish="b",control="run-20261221-063235",
                                                                 steering=steering)))
                road,finish="run-20261221-063753","run-20261221-064220"
                for key,ref in (("a",road),("b",finish)):
                    (root/key).mkdir()
                    (root/key/"series.json").write_text(json.dumps(dict(reference=ref)))
                    (root/ref).mkdir()
                    (root/ref/"run.json").write_text(json.dumps(dict(stream={"gs-packets.bin":ref})))
                digest=ordered_sprite.WORLD_APKS[candidate]
                installed=[finish]
                clocks=[]
                receipts={}
                @contextlib.contextmanager
                def swap(adb,a,b):
                    self.assertEqual((a.name,b.name),(road,finish))
                    installed.append(road)
                    try: yield
                    finally: installed.pop()
                def screen(adb,ref,arms,paired,**kw):
                    self.assertEqual(ref.name,installed[-1])
                    self.assertEqual(kw["archive"],digest)
                    self.assertEqual(arms,[candidate] if paired else [baseline,candidate])
                    folder=root/f"screen-{len(receipts)}"
                    folder.mkdir()
                    d=dict(apk=digest,stream=ref.name,modes=[0,4,baseline,candidate])
                    if paired:
                        expected={47:[5480,5534,6100],50:[5480,6100,6115],57:[5480,5534,6100]}.get(candidate,[5480,6100])
                        self.assertEqual((ref.name,kw["baseline"],clocks),(finish,baseline,expected))
                        d.update(improved=passed,noise=1,savings=[2,2,2] if passed else [0]*3,median=2 if passed else 0)
                    else:
                        self.assertTrue(kw["dispatch_clock"])
                        first=kw["turn_clock"] or (5480 if ref.name==road else 6100)
                        clocks.append(first)
                        runs=[]
                        for mode in arms:
                            path=root/f"{first}-{mode}"
                            path.mkdir()
                            settings=dict.fromkeys(CONTROLS,1)
                            (path/"run.json").write_text(json.dumps(dict(before=settings,after=settings)))
                            runs.append([path.name,"time",mode])
                        (folder/"series.json").write_text(json.dumps(dict(runs=runs)))
                        d.update(sequence=arms,clocks=first)
                    receipts[folder]=d
                    return folder
                def live(args):
                    self.assertTrue(args.condition)
                    self.assertEqual(args.reference.name,steering)
                    path=root/"live"
                    path.mkdir()
                    (path/"series.json").write_text(json.dumps(dict(road=args.road.name,screen=args.screen.name,
                                                            reference=steering,candidate=args.mode,baseline=args.baseline)))
                    return path
                def dispatch(value,first):
                    if value!=first: raise ValueError("wrong clock window")
                    return dict(first=first)
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                for attr,obj in dict(HERE=Path(tmp)/"source/android",connection=lambda _:None,screen=screen,
                                     screen_audit=receipts.__getitem__,temporary_road=swap,graphics=lambda *a:None,
                                     file_hash=lambda _:digest,driver_suite=lambda _:{47:8,48:9,50:19,57:16}.get(candidate,15),
                                     tour_upload_dispatch=dispatch,
                                     tour_dispatch=dispatch,clut_dispatch=dispatch,column_dispatch=dispatch,
                                     lane_dispatch=dispatch,inset_dispatch=dispatch,overlay_dispatch=dispatch,
                                     run_series=live,live_audit=lambda _:dict(metrics=dict(timing_pass=False))).items():
                    stack.enter_context(patch.object(ordered_sprite,attr,obj))
                ordered_sprite.series(SimpleNamespace(archive=digest,mode=candidate))
                trial,=root.glob(ordered_sprite.WORLD_TAGS[candidate]+"-*")
                result=ordered_sprite.audit_tour(trial)
                self.assertEqual("metrics" in result,passed)
                self.assertEqual((root/"live").exists(),passed)
                state=json.loads((trial/"series.json").read_text())
                for key,value in (("mixed_clock",state["road_clock"]),("overlay_clock",state["clock"]),
                                  ("archive","a"*64),("restored",{}),("complete",False),
                                  ("clock_controls",{}),("reference",road),("improved",not passed)):
                    (trial/"series.json").write_text(json.dumps(dict(state,**{key:value})))
                    with self.assertRaises(ValueError): ordered_sprite.audit_tour(trial)
                (trial/"series.json").write_text(json.dumps(state))
                path=root/state["clock"]/"series.json"
                data=json.loads(path.read_text())
                data["runs"][0][0]=f"5480-{baseline}"
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError): ordered_sprite.audit_tour(trial)

    def test_corrected_baseline_needs_its_own_steering_audit(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(mixed,"live_audit") as check:
            root=Path(tmp)
            ref=root/"corrected"
            for i,(baseline,candidate,name) in enumerate(((12,15,"old"),(0,12,"corrected"),(12,15,"corrected"))):
                folder=root/f"ordered-live-{i}"
                folder.mkdir()
                (folder/"series.json").write_text(json.dumps(dict(baseline=baseline,candidate=candidate,reference=name)))
                if i<2: (folder/"audit.json").touch()
            self.assertEqual(mixed.world_tour_baseline(root,ref),12)
            check.assert_not_called()
            (folder/"audit.json").touch()
            for passed in (False,True):
                check.return_value=dict(metrics=dict(timing_pass=passed))
                self.assertEqual(mixed.world_tour_baseline(root,ref),15 if passed else 12)
                check.assert_called_with(folder)

    def exercise(self,game,passed):
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            here=Path(tmp)/"source/android"
            root=Path(tmp)/mixed.REPOS[game]/"local/android"
            joint=root/"joint-efu-20261221-063228"
            joint.mkdir(parents=True)
            digest="a"*64
            if game=="toca3":
                (joint/"checked.json").write_text(json.dumps(dict(road="r",finish="f",steering="s",control="c")))
                for key in ("r","f"):
                    (root/key).mkdir()
                    (root/key/"series.json").write_text(json.dumps(dict(reference=key+"-ref")))
            calls=[]
            def screen(adb,ref,arms,paired,**kwargs):
                calls.append((ref.name,tuple(arms),paired,kwargs))
                return root/str(len(calls))
            def audit(path):
                _,modes,paired,opts=calls[int(path.name)-1]
                if paired: return dict(improved=passed)
                if opts.get("dispatch_clock") or opts.get("verify_only"): return {}
                return dict(sequence=[0,*modes,0],ms=[1,*[8 if i==32 else 2 if i in (12,15) else 10 for i in modes],1])
            def live(args):
                self.assertEqual((args.mode,args.baseline),(32,12 if game=="toca3" else 26))
                self.assertEqual(bool(args.road),game=="toca3")
                (root/"ordered-live-test").mkdir()
            for attr,val in dict(HERE=here,screen=screen,screen_audit=audit,connection=lambda a:None,
                                 file_hash=lambda p:digest,driver_suite=lambda p:3,
                                 run_series=live,live_audit=lambda p:dict(metrics=dict(timing_pass=False))).items():
                stack.enter_context(patch.object(mixed,attr,val))
            graphics=stack.enter_context(patch.object(mixed,"graphics"))
            swap=stack.enter_context(patch.object(mixed,"temporary_road",side_effect=lambda *a:contextlib.nullcontext()))
            mixed.series(SimpleNamespace(game=game,archive=digest))
            folder,=root.glob("mixed-*")
            state=json.loads((folder/"series.json").read_text())
            self.assertTrue(state["complete"])
            self.assertEqual((state["candidate"],state["improved"],"live" in state),(32,passed,passed))
            if passed: self.assertFalse(state["verdict"]["timing_pass"])
            self.assertEqual(graphics.call_count,int(game=="toca3"))
            self.assertEqual(swap.call_count,2 if game=="toca3" else 0)
            pair,=[v for v in calls if v[2]]
            self.assertEqual(pair[1],(32,))
            self.assertEqual(pair[3]["baseline"],state["baseline"])
            self.assertEqual([v[0] for v in calls if v[3].get("dispatch_clock")],
                             ["f-ref","r-ref"] if game=="toca3" else ["run-20261221-034607"])

    def test_live_requires_paired_gain_on_both_routes(self):
        for game in ("toca2","toca3"):
            for passed in (True,False):
                with self.subTest(game=game,passed=passed): self.exercise(game,passed)


class RingTests(unittest.TestCase):
    def test_interrupted_live_requires_one_new_unambiguous_process(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            folder=Path(tmp)/"interrupted"
            folder.mkdir()
            names=[f"run-20261221-17230{i}" for i in range(3)]
            data=dict(game="toca2",policy=ordered_audit.SPEED_POLICY,apk="d"*64,
                      runs=[dict(name=n) for n in names[:2]])
            def line(name): return f"toca2 {data['apk']} {name}\n"
            for i,n in enumerate(names,1):
                (folder/f"trial-{i:02}.log").write_text(line(n))
            trial=folder.parent/names[2]
            trial.mkdir()
            (trial/"timing.log").write_text("profile")
            stack.enter_context(patch.object(ordered_audit,"report",return_value={"samples":1}))
            stack.enter_context(patch.object(ordered_audit,"records",return_value=(None,None,None,{"fields":1700})))
            def recover(): return ordered_audit.interrupted(folder,data,[26,34,26,26],[26,34])
            self.assertEqual(recover()[-1]["name"],names[-1])
            self.assertEqual(len(data["runs"]),2)
            data["condition"]=ordered_live.condition_policy()
            self.assertEqual(recover()[-1]["mode"],26)
            for text in ("",line(names[0]),line(names[2])*2):
                (folder/"trial-03.log").write_text(text)
                with self.assertRaises(ValueError): recover()

    def test_headless_conditioning_is_complete_and_bound_to_each_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            state=dict(micro={"0":{},"4":{}})
            before=dict(model="phone",android="15",build="test",low_power="0",thermal="0",wakefulness="Awake",
                        policy3_max_khz="2592000",policy7_max_khz="2227200",battery_deci_c="380")
            run=dict(before=before,after=before)
            def audit(): screen_conditions(folder,state,[run])
            audit()  # Legacy exact-only screen.
            samples={}
            for i,key in enumerate(("micro-0","micro-4","replay-00")):
                p=folder/f"{key}.condition"
                p.write_text(f"2592000 2227200 {375+i} 0\n"*3)
                samples[key]=pilot_manifest.file_hash(p)
            with self.assertRaises(ValueError): audit()
            state["condition"]=dict(ordered_live.condition_policy(),samples=samples)
            audit()
            run["preflight"]=samples["replay-00"]
            state["micro_power"]={}
            for i in (0,4):
                key=f"micro-{i}"
                p=folder/f"{key}.power.json"
                p.write_text(json.dumps(dict(run,mode=i,preflight=samples[key])))
                state["micro_power"][key]=pilot_manifest.file_hash(p)
            audit()
            for change in (dict(thermal="3"),dict(wakefulness="Asleep"),dict(policy3_max_khz="1920000"),
                           dict(policy7_max_khz="1843200"),dict(battery_deci_c="381")):
                run["before"]=dict(before,**change)
                with self.assertRaises(ValueError): audit()
            run["before"]=before
            run["preflight"]=samples["micro-4"]
            with self.assertRaises(ValueError): audit()
            run["preflight"]=samples["replay-00"]
            extra=folder/"replay-01.condition"
            extra.write_text("2592000 2227200 377\n"*3)
            with self.assertRaises(ValueError): audit()
            extra.unlink()
            for name in ("micro-0.condition","replay-00.condition","micro-4.power.json"):
                p=folder/name
                content=p.read_bytes()
                p.unlink()
                with self.assertRaises(ValueError): audit()
                p.write_bytes(content+b" ")
                with self.assertRaises(ValueError): audit()
                p.write_bytes(content)
            state["condition"]["ready_deci_c"]=380
            with self.assertRaises(ValueError): audit()
            state["condition"]=dict(ordered_live.condition_policy(cool_retry=True),samples=samples)
            with self.assertRaises(ValueError): audit()
            state["cool_retry"]=True
            with self.assertRaises(ValueError): audit()  # The same rows exceeded 36.2 C.
            for key in samples:
                p=folder/f"{key}.condition"
                p.write_text("2592000 2227200 362 0\n"*3)
                samples[key]=pilot_manifest.file_hash(p)
            run["preflight"]=samples["replay-00"]
            with self.assertRaises(ValueError): audit()  # Micro journals still bind the warm samples.
            for key in state["micro_power"]:
                p=folder/f"{key}.power.json"
                p.write_text(json.dumps(dict(json.loads(p.read_text()),preflight=samples[key])))
                state["micro_power"][key]=pilot_manifest.file_hash(p)
            audit()
            state["cool_retry"]=1
            with self.assertRaises(ValueError): audit()

    def test_require_first_cool_sequence_and_actual_trial_limits(self):
        cool="2592000 2227200 377\n"
        hot="2592000 2227200 378\n"
        slow="1920000 1843200 360\n"
        ordered_live.check_condition(cool*2+slow+hot+cool*3)
        ready="2592000 2227200 359\n"
        ordered_live.check_condition(cool*3+ready*2+slow+ready*3,359)
        for text,limit in ((cool*3,359),(ready*3+cool,359),(ready*3,363),(ready*3+cool*3,362)):
            with self.assertRaises(ValueError): ordered_live.check_condition(text,limit)
        for text in (cool*2,hot*91,cool*4,slow*89+cool*3,cool*2+slow,cool*2+hot):
            with self.assertRaises(ValueError): ordered_live.check_condition(text)
        before=dict(policy3_max_khz="2592000",policy7_max_khz="2227200",battery_deci_c="380",thermal="0",low_power="0")
        ordered_live.check_operating_range(dict(before=before,after=dict(before,battery_deci_c="381")))
        for change in (dict(policy7_max_khz="1843200"),dict(policy3_max_khz="1920000"),dict(thermal="1"),dict(low_power="1")):
            with self.assertRaises(ValueError):
                ordered_live.check_operating_range(dict(before=before,after=dict(before,**change)))
        for temp in ("381","400","0"):
            with self.assertRaises(ValueError):
                ordered_live.check_operating_range(dict(before=dict(before,battery_deci_c=temp),after=before))

    def test_thermal_service_can_lag_recovered_ceilings(self):
        old="2592000 2227200 374\n"
        ready="2592000 2227200 374 0\n"
        lag="2592000 2227200 374 3\n"
        sequence=lag*3+ready*2+lag+ready*3
        ordered_live.check_condition(sequence)
        for bad in (lag*3,ready+lag+ready*2,lag*3+ready*4,ready+old+ready,lag.replace(" 3\n"," 7\n")+ready*3):
            with self.assertRaises(ValueError): ordered_live.check_condition(bad)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"trial.condition"
            with self.assertRaises(ValueError): ordered_live.condition(lambda *_:old*3,path)
            sha=ordered_live.condition(lambda *_:sequence.rstrip(),path)
            self.assertEqual(sha,pilot_manifest.file_hash(path))
            self.assertEqual(path.read_text(),sequence)

    def test_recorded_limits_cannot_be_mixed(self):
        policy=ordered_live.condition_policy()
        old=dict(ceilings=[2592000,2227200],max_start_deci_c=362)
        self.assertEqual(ordered_live.condition_limits(policy),(377,380))
        self.assertEqual(ordered_live.condition_limits(ordered_live.condition_policy(cool_retry=True)),(362,380))
        for recorded in (None,old,dict(old,ready_deci_c=359)):
            ready,maximum=ordered_live.condition_limits(recorded)
            self.assertEqual(ready,359 if recorded and "ready_deci_c" in recorded else 362)
            before=dict(policy3_max_khz="2592000",policy7_max_khz="2227200",battery_deci_c="364",thermal="0",low_power="0")
            with self.assertRaises(ValueError):
                ordered_live.check_operating_range(dict(before=before,after=before),maximum)
        for bad in (dict(old,ready_deci_c=377),dict(policy,max_start_deci_c=400),dict(policy,ready_deci_c=359),
                    dict(policy,ceilings=[1920000,1843200]),dict(old,max_start_deci_c=380),{}):
            with self.assertRaises(ValueError): ordered_live.condition_limits(bad)

    def test_clio_epochs_cannot_borrow_world_tour_window_or_lose_warmup(self):
        rows=[f"[ring-field] {f} 2047 4 1 0 2 3 5 1 32" for f in range(7100,7300)]
        totals=dict(loads=2047*200,commands=800,cuts=200,deferred=0)
        epochs=ring_fields(rows,47,totals,clio_end=7300)
        self.assertEqual((epochs["first"],epochs["count"],epochs["words"]),(7100,200,6400))
        with self.assertRaises(ValueError): ring_fields(rows,47,totals)
        for bad in (rows[1:],rows[:-1],rows[::-1],[rows[1],*rows[1:]]):
            with self.assertRaises(ValueError): ring_fields(bad,47,totals,clio_end=7300)
        for key in totals:
            with self.assertRaises(ValueError):
                ring_fields(rows,47,{**totals,key:totals[key]+1},clio_end=7300)
        with self.assertRaises(ValueError): ring_fields(rows,61,totals,clio_end=7300)

    def test_original_epochs_survive_only_valid_joins(self):
        def trial(mode):
            join=int(mode in (36,61))
            blocks=[100]*6+[27,56,56,0]
            totals=dict(loads=1000+2046*sum(blocks),commands=2000,cuts=sum(blocks),deferred=join*sum(blocks))
            rows=[]
            for i,n in enumerate(blocks):
                totals[f"f{5400+i*100}"]=join*n
                for j in range(100):
                    cut=int(j<n)
                    rows.append(f"[ring-field] {5400+i*100+j} {2046*cut+1} 1 {cut} {cut*join} {1+cut*(1-join)} 3 5 1 32")
            return rows,totals,dict(counters=dict(mode=mode),ring=totals,epochs=ring_fields(rows,mode,totals))
        base=trial(15)[2]
        rows,totals,candidate=trial(36)
        with self.assertRaises(ValueError): ring_fields(rows,39,totals)
        for mode in (39,42,45,47,48,50,52,54,56,57):
            no_join=trial(mode)[2]
            passes=[200]*6+[127,156,156,100]
            manifest=dict(game="toca3",joint_vu=True,ordered=no_join)
            self.assertEqual(world_tour_passes(manifest,passes),passes)
            with self.assertRaises(ValueError): world_tour_passes(manifest,[100]*10)
            with self.assertRaises(ValueError): world_tour_passes(dict(manifest,ordered=dict(no_join,epochs={})),passes)
            with self.assertRaises(ValueError): ring_fields(rows,mode,totals)
        palette_coverage({15:base,36:candidate})
        control=dict(trial(47)[2],upload=dict(joined=0),**ordered_live.TOUR_COVERAGE["steering"])
        ring=dict(trial(61)[2],upload=dict(joined=0),**ordered_live.TOUR_COVERAGE["steering"])
        palette_coverage({47:control,61:ring})
        self.assertEqual(world_tour_passes(dict(game="toca3",joint_vu=True,ordered=ring),[100]*10),passes)
        for key in ("epochs","upload","tour","prefix"):
            with self.assertRaises(ValueError): palette_coverage({47:control,61:dict(ring,**{key:{}})})
        with self.assertRaises(ValueError): palette_coverage({15:base,61:ring})
        with self.assertRaises(ValueError): ordered_live.tour_ring(ring,"steering")
        m=dict(game="toca3",joint_vu=True,ordered=candidate)
        self.assertEqual(world_tour_passes(m,[100]*10),[200]*6+[127,156,156,100])
        for bad in ([99]+[100]*9,[100]*9,[100]*9+[101]):
            with self.assertRaises(ValueError): world_tour_passes(m,bad)
        for bad in (dict(m,game="toca2"),dict(m,joint_vu=False)):
            with self.assertRaises(ValueError): world_tour_passes(bad,[100]*10)
        for field,value in ((1,5401),(2,2046),(4,0),(5,0),(6,2),(7,6),(10,0)):
            damaged=rows[0].split()
            damaged[field]=str(value)
            with self.subTest(field=field),self.assertRaises(ValueError):
                ring_fields([" ".join(damaged),*rows[1:]],36,totals)
        rows[0]=rows[0].replace(" 1 32"," 1 64")
        candidate["epochs"]=ring_fields(rows,36,totals)
        with self.assertRaises(ValueError): palette_coverage({15:base,36:candidate})
        with self.assertRaises(ValueError): ring_fields(rows[:-1],36,totals)


class PolishTests(unittest.TestCase):
    def test_wsl_archive_order_and_missing_digest(self):
        stage=PureWindowsPath(r"\\wsl.localhost\Pilot-Distro\root\private stage")
        paths=["arm/libps2game.a","arm64-vu.a"]
        rows=[f"{c*64}  {name}\n" for c,name in zip("ab",paths)]
        with patch.object(pilot_manifest.subprocess,"check_output",return_value="".join(rows)) as call:
            self.assertEqual(pilot_manifest.staged_hashes(stage,paths),dict(zip(paths,("a"*64,"b"*64))))
            self.assertEqual(call.call_args.args[0],["wsl.exe","-d","Pilot-Distro","--cd",
                             "/root/private stage","--exec","/usr/bin/sha256sum","--",*paths])
            for result in (rows[0],"".join(reversed(rows)),rows[0]+rows[0],rows[0]+rows[1][1:]):
                call.return_value=result
                with self.assertRaises(ValueError): pilot_manifest.staged_hashes(stage,paths)

    def test_palette_sprite_retains_decode_and_prefix(self):
        base=dict(counters=dict(mode=34),decode=dict(jobs=2),palette=dict(loads=8,groups=8,fallback=0))
        arm=dict(base,counters=dict(mode=38),sprite16=dict(prims=2))
        palette_coverage({34:base,38:arm})
        for bad in (dict(arm,decode=dict(jobs=3)),dict(arm,palette=dict(loads=8,groups=1,fallback=0))):
            with self.assertRaises(ValueError): palette_coverage({34:base,38:bad})
        with self.assertRaises(ValueError): palette_coverage({26:base,38:arm})

    def test_prefix_coverage(self):
        def arms():
            return {i:dict(counters=dict(mode=i,accepted=87),batches=dict(selected=12),
                           decode=dict(jobs=10),**({} if i==26 else dict(
                               palette=dict(loads=58,groups=58 if i==34 else 9,fallback=2)))) for i in (26,34,35)}
        palette_coverage(arms())
        for key,field in (("counters","accepted"),("batches","selected"),("decode","jobs"),
                          ("palette","loads"),("palette","fallback")):
            a=arms()
            a[35][key][field]+=1
            with self.assertRaises(ValueError): palette_coverage(a)
        a=arms()
        a[35]["palette"]["groups"]=58
        with self.assertRaises(ValueError): palette_coverage(a)
        with self.assertRaises(ValueError): palette_coverage({34:a[34]})

    def test_diagnostics_choose_indexed_only_and_never_promote(self):
        for best in polish.INDEXED:
            with self.subTest(best=best),tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
                root=Path(tmp)
                prior=root/"ordered-live-20261221-100109"
                prior.mkdir()
                (prior/"series.json").write_text(json.dumps(dict(reference="ref",baseline=15,candidate=26)))
                (root/"ref").mkdir()
                (root/"ref/run.json").write_text(json.dumps(dict(inputs=dict(initial_state_sha256="b"*64))))
                calls=[]
                live=[]
                def screen(adb,ref,arms,paired,**kw):
                    calls.append((arms,paired,kw.get("baseline")))
                    return root/str(arms[0])
                def audit(p):
                    if p.name=="26":
                        seq=[0,26,34,35,28,29,30,0]
                        return dict(sequence=seq,ms=[1 if i==34 else 2 if i==best else 3 for i in seq])
                    return dict(improved=p.name!="34",noise=.1,savings=[1,1,1])
                def run(args):
                    live.append((args.baseline,args.mode))
                    return root/"trial"
                digest="a"*64
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                stack.enter_context(patch.multiple(polish,ROOT=root,file_hash=lambda p:digest,driver_suite=lambda p:3,
                    connection=lambda args:lambda *cmd:"b"*64,screen=screen,screen_audit=audit,run_series=run,
                    live_audit=lambda p:dict(metrics=dict(timing_pass=p==prior))))
                _,s=polish.series(SimpleNamespace(archive=digest))
                self.assertEqual(calls[1:],[([i],True,26) for i in (34,35,best)])
                self.assertEqual(live,[(26,35),(26,best)])
                self.assertTrue(s["complete"])
                self.assertFalse(s["trials"][-1]["comparison"]["timing_pass"])
