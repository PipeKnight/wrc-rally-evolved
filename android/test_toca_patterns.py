"""Exercise command, field and independent dispatch reconciliation."""
import unittest

from toca_patterns import coverage,lengths


class Patterns(unittest.TestCase):
    log="[vif1] 00:100 17:100 68:100 6C:100 6E:100 74:100\n"
    blocks=[dict(first=8000,unpack={"68/x":[100,900,0],"6C/x":[100,400,0],
                                   "6E/x":[100,300,0],"74/x":[100,600,0]},
                 programs={"ABCD0123456789EF/0100/0/0":[100,100,100],
                           "ABCD0123456789EF/0200/1/0":[100,100,100]})]
    text="".join(f"F {f} 6 22 4 5 4 1 ABCD0123456789EF:2\n" for f in range(8001,8101))+(
        "B 8100 200 30 0\nO 17 100 0\nR 100 00000000\nR 100 6C018001 68038002 6E038003 74038004\n")

    def test_partial_does_not_count_twice(self):
        data=coverage(self.log,self.blocks,self.text)
        self.assertEqual((data["commands"],data["eligible"],data["groups"]),(600,500,200))
        self.assertEqual(data["blocks"][0]["paired_v4"],100)
        self.assertEqual(list(lengths([0x68008000,0x6E008000,0x74008000])),
                         [(104,768),(110,256),(116,512)])

    def test_damage(self):
        for old,new in (("8002","8001"),("89EF:2","89EF:1"),("6 22","6 23"),("4 1 ABC","4 0 ABC"),
                        ("6C018001","EC018001"),("6E038003","6E048003"),("74038004","74038004 00000000"),
                        ("17 100","17 99"),("200 30","200 201"),("R 100 00000000","R 50 00000000\nR 50 00000000")):
            with self.subTest(old=old),self.assertRaises(ValueError):
                coverage(self.log,self.blocks,self.text.replace(old,new,1))
        with self.assertRaises(ValueError): coverage(self.log,self.blocks,self.text+"R 2 00000000\n")
