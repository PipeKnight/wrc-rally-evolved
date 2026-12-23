from pathlib import Path
import tempfile
import unittest

from pilot_manifest import file_hash
import wrc_reader


class ReaderTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.rows={}
        self.surface=[]
        self.callbacks=[]
        self.images=[]
        for i in range(200):
            t=50_000_000*(i+1)
            self.rows[13901+i]=[13901+i,t-20,t-10,t+10,0,0,0,0,0,0,t]
            self.surface.append(f"{t} {t+5} 1")
            self.callbacks.append(f"C {i} {t+15} {t+16}")
            self.images.append(f"A {i} {t+17} {t+3}")
        self.stop=t+30
        self.empty=self.drained=self.errors=0

    def check(self,policy="fifo",diagnostic=False,alter=None):
        n=len(self.images)
        header=(f"R {policy} 555 {len(self.callbacks)} {self.empty} {n} {self.drained} {self.errors} "
                f"{self.stop} {self.stop+10} {self.stop+20}")
        def write(name,rows):
            (self.path/name).write_text("\n".join(rows)+"\n")
        write("rig-reader.txt",[header,*self.callbacks,*self.images])
        write("rig-surface.txt",self.surface)
        write("rig-images.txt",[row.split()[2] for row in self.images])
        write("result.txt",["INSTRUMENTATION_RESULT: pid=555",f"INSTRUMENTATION_RESULT: presented={n}"])
        m=dict(observed=dict(present=wrc_reader.presentation(policy)),
               reader={k:file_hash(self.path/k) for k in wrc_reader.FILES})
        if alter: alter(m)
        return wrc_reader.audit(self.path,m,self.rows,policy,diagnostic=diagnostic)

    def test_multiple_per_callback_and_final_drain(self):
        self.callbacks[3]="C 3 202000000 202000001"
        self.images[2]="A 2 201000000 150000003"
        self.images[3]="A 2 201000002 200000003"
        self.images[-1]=f"A -1 {self.stop+11} 10000000003"
        self.empty=2
        self.drained=1
        r=self.check()
        self.assertEqual((r["max_per_callback"],r["empty"],r["drained"],r["missing"]),(2,2,1,0))
        self.drained=0
        with self.assertRaises(ValueError): self.check()

    def test_missing_buffer_is_never_repaired(self):
        del self.images[100]
        self.empty=1
        with self.assertRaises(ValueError): self.check()
        self.assertEqual(self.check("mailbox",True)["missing"],1)
        with self.assertRaises(ValueError): self.check("mailbox")

    def test_hold_is_diagnostic_and_requires_evidence(self):
        with self.assertRaises(ValueError): self.check("fifo-hold",True)
        t=9_000_000_015
        self.callbacks[179]=f"C 179 {t} {t+400_000_000}"
        del self.callbacks[180:188]
        del self.images[179:187]
        self.images[179]=f"A 179 {t+400_000_002} {t+400_000_000}"
        for i in range(180,len(self.callbacks)):
            self.callbacks[i]=self.callbacks[i].replace(f"C {i+8} ",f"C {i} ")
            self.images[i]=self.images[i].replace(f"A {i+8} ",f"A {i} ")
        r=self.check("mailbox-hold",True)
        self.assertEqual((r["missing"],r["returned_during_hold"],r["hold_ms"]),(8,8,400))
        with self.assertRaises(ValueError): self.check("mailbox-hold")

    def test_wrong_journal_identity_and_native_error(self):
        for alter in (lambda m:m["reader"].clear(),lambda m:m["observed"].update(present="Mailbox"),
                      lambda m:(self.path/"result.txt").write_text("INSTRUMENTATION_RESULT: pid=65\n"),
                      lambda m:(self.path/"rig-images.txt").write_text("5\n")):
            with self.assertRaises(ValueError): self.check(alter=alter)
        self.errors=1
        with self.assertRaises(ValueError): self.check()
        self.errors=0
        self.surface[2]=self.surface[2][:-1]+"2"
        with self.assertRaises(ValueError): self.check()
        del self.surface[2]
        with self.assertRaises(ValueError): self.check()
