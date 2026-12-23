"""Exercise real submit, first-picture and material boundaries with small synthetic logs."""
import unittest

from toca_demand import join_queue,physical


class Physical(unittest.TestCase):
    large="[large] 0 1 11 1024 1 1 1023 0"
    first=("[batch-map] 0 1 11 1024 2 3 2 1 1 0 49 1 2 9 1 "
           "14906 561664 0 0 0 0 1 1 1 1 16 27459 279046 0 19 0 0 0 0 1 1023 10000")
    last="[batch-map] 101 2 0 1 0 0 0 1 1 0 49 1 2 7 0 27459 279046 4278190080 20 0 0 0 2 1 1 25"

    def test_large_is_adjacent_and_matches_materials(self):
        a,b,c=self.large,self.first,self.last
        fields=physical([a,b,c],100,102,False)
        self.assertEqual((fields[100]["large_sprites"],fields[100]["large_triangles"]),(1,1023))
        self.assertEqual(fields[101]["masked_batches"],1)
        for rows in ([b,c],[a,a,b,c],[a,c,b],[a,b,c,a],[a,b,c,c],[a,b],[a,b,a,c],
                     [a,b,c,c.replace("101 2","0 3")],[a,b,c.replace("101 2","101 1")],
                     [a,b,c.replace("101 2","101 3")],[a,b,c.replace("101","100")],
                     [a,b,c.replace("1 0 0 0 1","1 0 1 0 1")],[a,b,c[:-3]],
                     *([bad,b,c] for bad in (a[:-2],a+" 0",a[:-1]+"1",a.replace("11","12"),
                                           a.replace("1023","1022"),a.replace("1 1 1023","0 1 1023")))):
            with self.subTest(rows=rows),self.assertRaises(ValueError): physical(rows,100,102,False)

    def test_mobile_increment_belongs_to_the_next_present(self):
        rows=["101 0 5 0 0 160 a","102 0 1 0 0 16 b"]
        def verify(wire,counts):
            fields=physical([self.large,self.first,self.last],100,102,False)
            join_queue(fields,wire,{101:[0,counts[0]],102:[0,counts[1]]})
            return fields
        self.assertEqual(verify(rows,[1,2])[100]["path1"],5)
        for wire,counts in ((rows,[0,2]),(rows,[2,2]),(rows,[1,3]),(rows[::-1],[1,2]),(rows[:-1],[1,2])):
            with self.assertRaises(ValueError): verify(wire,counts)

    def test_tour_epoch_and_submit_are_distinct(self):
        def pair(marker,serial,index=0):
            return [f"[tour-shapes] {serial} {index} 7 1 1 0 1 0 0",
                    self.last.replace("101 2 0",f"{marker} {serial} {index}")]
        rows=pair(0,1)+pair(0,1,6)+pair(0,2)+pair(101,3)
        fields=physical(rows,100,102,True)
        self.assertEqual((fields[100]["batches"],fields[100]["passes"],fields[101]["passes"]),(3,2,1))
        for bad in (rows[1:],rows[:1]+rows,rows+rows[:1],[rows[0].replace("7","6"),*rows[1:]]):
            with self.assertRaises(ValueError): physical(bad,100,102,True)
