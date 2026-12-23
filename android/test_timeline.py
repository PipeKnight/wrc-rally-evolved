import unittest

from timeline_report import Submit, check_commands, check_submit, group_passes, release


class TimelineTests(unittest.TestCase):
    def test_palette_flush_needs_an_independent_compute_interval_before_present(self):
        a=Submit(0,0,1,2,3,4,50,100,200,0,0,5700,25,0,1,20,80,0,4)
        b=Submit(10,12,13,14,15,16,75,210,220,220,232,5700,30,1,1,100,80,0,4)
        def verify(*rows):
            group_passes(range(5700,5701),rows,{"palette":1,"passes":2},
                         {"first":5700,"last":5701,"compute_passes":2})
        verify(a,b)
        for fault in (dict(complete=0),dict(t1=211),dict(t3=204),dict(acquire=1),dict(packet=31)):
            with self.assertRaises(ValueError): verify(a._replace(**fault),b)
        check_commands(a,1,[(25,3,128,1,0,0,2046,0)],present=False)
        with self.assertRaises(ValueError): check_commands(a,1,[(25,3,128,1,0,0,2045,0)],present=False)

    def test_tail_threshold_can_be_crossed_by_padding(self):
        # A 96-byte packet cannot fit at 224 in a 256-byte ring. It wraps;
        # the tail store that skips the last 32 bytes precedes the second pop.
        trace=[[224,352],[160,256],[0,20],[10,30]]
        self.assertEqual(release(224,*trace),(0,10,"pop"))
        for target in (225,256):
            self.assertEqual(release(target,*trace),(1,20,"wrap"))
        self.assertEqual(release(257,*trace),(1,30,"pop"))
        with self.assertRaises(ValueError): release(353,*trace)
        with self.assertRaises(ValueError): release(160,*trace)

    def test_map_callback_can_arrive_after_surface_return(self):
        # GPU ticks have no calibrated offset against the host clock.
        submit=Submit(10,12,13,14,15,16,75,1000,1020,1020,1032,6500,30,45,11,100,80,0,4)
        args=(6501,[6501,8,9,40,0,0,0,0,0,0,18],[3,7,6501,3,7],45,52.08)
        check_submit(submit,*args)
        for fault in (dict(complete=0),dict(t3=1020),dict(t2=1019),dict(field=6501),
                      dict(offset=46),dict(submitted=19),dict(acquire=7)):
            with self.assertRaises(ValueError): check_submit(submit._replace(**fault),*args)

    def test_command_stream_must_end_at_its_own_present(self):
        s=Submit(10,12,13,14,15,16,75,1000,1020,1020,1032,6500,30,0,3,100,80,0,4)
        upload=(24,0,40,1,0,0,2,0)
        draw=(26,5,16,1,10,16,0,2)
        display=(30,4,64,64,0,0,0,0)
        check_commands(s,20,[upload,draw,display])
        for bad in ([upload,draw],[draw,upload,display],[upload,display,display],
                    [upload,draw,(29,*display[1:])],[upload,(*draw[:4],0,*draw[5:]),display],
                    [(19,*upload[1:]),draw,display]):
            with self.assertRaises(ValueError): check_commands(s,20,bad)
