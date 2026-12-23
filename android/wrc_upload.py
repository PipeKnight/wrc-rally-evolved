"""Compare the two pinned upload-ring eviction predicates in the same SS1 replay."""
from profile_frontend import once


OLD="    while (!g_cache_ring.empty() && g_cache_ring.front().offset < g_cache_head + words)"
OVERLAP="g_cache_ring.front().offset + g_cache_ring.front().words > g_cache_head"


def predicate(code):
    # Keep wrap handling and the in-flight serial test intact. The original
    # WRC test lacks the second half of the half-open intersection test.
    return once(code,OLD,OLD[:-1]+" &&\n           (!wrc_upload::fixed || "+OVERLAP+"))")


def gpu(code):
    code=predicate(code)
    for anchor,metric in (("        g_cache_ring.pop_front();","evictions"),
                          ("        g_cache_head = 0;","wraps"),
                          ("    g_cache_head += words;","inserts")):
        code=once(code,anchor,anchor+f"\n    ++wrc_upload::row().{metric};")
    a="        bool cached = cache_find(key, bytes, n, offset);"
    code=once(code,a,a+"""
        auto& stats=wrc_upload::row();
        ++stats.requests;
        stats.bytes+=n;
        stats.hits+=cached;""")
    a="                submit(nullptr);\n                cached = cache_insert(key, bytes, n, offset);"
    code=once(code,a,"""                ++stats.blocked;
                stats.disjoint+=((n+3)/4+1<=kCacheWords/4 &&
                    g_cache_ring.front().offset+g_cache_ring.front().words<=g_cache_head);
                const auto serial=g_serial;
                submit(nullptr);
                stats.forced+=serial!=g_serial;
                cached = cache_insert(key, bytes, n, offset);
                stats.retry_miss+=!cached;""")
    a="        if (cached) source = 0x80000000u;"
    code=once(code,a,a+"""
        stats.cached+=cached;
        stats.resident=g_cache_ring.size();
        stats.peak=std::max(stats.peak,stats.resident);""")
    a="    finish_tiles(true);  // the helper's lists go into the arena before it is measured, copied or uploaded"
    return '#include "wrc_upload.hpp"\n'+once(code,a,a+"\n    ++wrc_upload::row().submits;")


def instrument(out):
    p=out/"gpu.cpp"
    p.write_text(gpu(p.read_text()))
    for name,old,new in (("gs_stream.hpp","wrc_pass::field=marker;","wrc_upload::begin(marker);"),
                         ("gs.cpp","wrc_pass::field=wrc_wire::rx.field=h.arg0;",
                          "wrc_upload::begin(wrc_wire::rx.field=h.arg0);")):
        p=out/name
        p.write_text('#include "wrc_upload.hpp"\n'+once(p.read_text(),old,new))
    p=out/"game.cpp"
    code=once(p.read_text(),"ok=ok && wrc_pass::report()","ok=ok && wrc_upload::report() && wrc_pass::report()")
    code=once(code,"!wrc_matrix::report(true)","!wrc_upload::report() || !wrc_matrix::report(true)")
    p.write_text('#include "wrc_upload.hpp"\n'+code+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_wrcUpload(JNIEnv*,jobject,jint arm){
    wrc_upload::fixed=arm;
}
""")
    p=out/"Probe.java"
    a="    private native void placement(int core);"
    code=once(p.read_text(),a,a+"\n    private native void wrcUpload(int arm);")
    a="            wrcPass(arm,clock);"
    p.write_text(once(code,a,a+"""
            int upload=Integer.parseInt(args.getString("wrcUpload","-1"));
            if(upload<0 || upload>1 || clock) throw new IllegalArgumentException("bad SS1 upload trial");
            wrcUpload(upload);"""))


def counters(log,arm,begin,end):
    header,=[v for v in log.splitlines() if v.startswith("[ss1-upload] ")]
    if header!=f"[ss1-upload] fixed={arm} invalid=0" or arm not in (0,1):
        raise ValueError("unverified SS1 upload policy")
    keys="requests bytes hits cached blocked disjoint resident peak submits inserts evictions wraps forced retry_miss".split()
    rows={}
    live=0
    for line in log.splitlines():
        if not line.startswith("[ss1-ring] "): continue
        _,f,*values=line.split()
        f=int(f)
        d=dict(zip(keys,map(int,values),strict=True))
        live+=d["inserts"]-d["evictions"]
        if (f!=begin+len(rows) or min(d.values())<0 or not d["submits"] and begin!=13900 or
                not d["hits"]<=d["cached"]<=d["requests"]<=d["bytes"]//256 or
                d["inserts"]!=d["cached"]-d["hits"] or d["resident"]!=live or
                (d["requests"] and live>d["peak"]) or d["peak"]>(4<<20)//65 or
                not d["disjoint"]<=d["blocked"]<=d["requests"]-d["hits"] or
                d["forced"]>min(d["submits"],d["blocked"]) or d["wraps"]>d["inserts"] or
                d["retry_miss"]>min(d["blocked"],d["requests"]-d["cached"]) or
                d["blocked"]-d["retry_miss"]>d["inserts"] or
                arm and d["disjoint"]):
            raise ValueError("bad SS1 upload counts: "+line)
        rows[f]=d
    if list(rows)!=list(range(begin,end)) or not any(r["cached"] for r in rows.values()):
        raise ValueError("incomplete SS1 upload journal")
    return rows
