"""Verify physical identity and whole-command pricing across cache histories."""
import unittest

from dtm_material_cost import costs,keyed,HEADER,ROW


class PhysicalCost(unittest.TestCase):
    coverage=dict(counters=dict(mode=43),batches=dict(selected=6))
    pairs=("[draw-key] 8700 5 0 64 1 2 1",
           "[batch-map] 8700 5 0 3 2 4 2 1 1 0 49 1 2 123 0 27459 279046 4278190080 20 0 0 0 2 1 3 25",
           "[draw-key] 8700 5 1 64 1 2 1",
           "[batch-map] 8700 5 1 3 2 4 2 1 1 0 49 1 2 124 0 27459 279046 4278190080 20 0 0 0 2 1 2 12 "
           "27459 279046 0 20 0 0 0 2 1 1 13")

    def price(self,rows):
        raw=HEADER.pack(0x31434f54,17,8700,8,43,1,2,32,1.)+b"".join(
            ROW.pack(8700,5,i,2,5,64,1,7,3,2,123+i,0) for i in range(2))
        clock=dict(first=8700,tick=1.,descriptors="test",ms_per_field=1.,
                   draws=[dict(field=8700,serial=5,index=i,path="general",prims=3,table=1,key=1,
                               setups=2,signature=123+i,ticks=40+60*i) for i in range(2)])
        return costs(keyed("\n".join(rows),self.coverage),raw,clock)

    def test_mixed_draw_is_indivisible(self):
        result=self.price(self.pairs)
        self.assertEqual(result["groups"]["masked"]["ticks"],40)
        self.assertEqual(result["groups"]["general"]["ticks"],100)
        self.assertEqual(result["families"][0]["prims"],3)

    def test_wrong_physical_join(self):
        a,b,c,d=self.pairs
        for rows in ([c,d,a,b],[a,c,b,d],[a,b,c],[a,b,c,d,c,d],
                     *([a.replace("64 1 2 1",bad),b,c,d] for bad in ("64 1 1 1","64 1 2 0","65 1 2 1","64 2 2 1")),
                     *([a,b.replace(old,bad),c,d] for old,bad in (("123","124"),("2 1 1 0","2 1 0 0"),
                                                                  ("2 1 3 25","2 2 3 25"),("3 25","3 2")))):
            with self.subTest(rows=rows),self.assertRaises(ValueError): self.price(rows)
