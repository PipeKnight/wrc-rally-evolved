"""Use journal boundaries and per-thread observations, never inferred trial completions."""
import json
import unittest

import toca_external as external
from toca_review import finished,QueueStopped


class PostRun(unittest.TestCase):
    def test_only_closed_leases(self):
        def line(event,task="toca2:normal",second=1,**values):
            return (json.dumps(dict(time=f"2026-12-23T08:13:{second:02}+02:00",event=event,
                                    task=task,**values))+"\n").encode()
        start=line("start",retry=None)
        stop=line("exit",second=2,code=1)
        self.assertEqual(finished(start+stop[:-1]),[])
        jobs=finished(start+stop+line("start","toca3:group",3,retry="d"*64))
        self.assertEqual(jobs,[(json.loads(start),json.loads(stop))])
        terminal=line("error","toca3:group",3,error="low memory")
        with self.assertRaises(QueueStopped) as caught: finished(start+stop+terminal)
        self.assertEqual(caught.exception.completed,jobs)
        with self.assertRaises(ValueError): finished(start+stop+terminal+start)
        for raw in (stop,start*2,start+line("exit","toca3:normal",code=0),start+line("exit",second=0,code=0),
                    line("start",retry="bad"),start+stop+line("start",second=3,retry=None)):
            with self.assertRaises(ValueError): finished(raw)

    def test_external_attribution(self):
        data=[dict(thread=thread,first=f,cpu_ms=1024.,count=5,overruns=3,
                   functions={"external":3,"unmapped":1,"ps2::vif::run()":1})
              for thread in external.THREADS for f in range(8700,11700,100)]
        outside=[dict(thread=r["thread"],first=r["first"],external=3,
                      hits=[["-","-","-","unknown",1],["libc.so","memcpy","ps2::gif::scan()","import/memcpy",2]])
                 for r in data]
        def run(rows): return external.windows("toca2",data,data,rows)
        main=run(outside)[0]
        self.assertEqual(main["outside"]["libraries"],{"libc.so":60,"-":30})
        self.assertEqual(main["outside"]["lr_families"],{"gif_scan":60,"-":30})
        self.assertEqual(main["origins"]["delivery_pct"],62.5)
        self.assertEqual(main["origins"]["external"],90)
        for bad in (outside[:-1],outside+[outside[0]],[*outside[:-1],dict(outside[-1],external=4)],
                    [*outside[:-1],dict(outside[-1],hits=[["-","memcpy","-","unknown",3]])]):
            with self.assertRaises(ValueError): run(bad)
