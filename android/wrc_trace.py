"""Instrument the two WRC workers in a private diagnostic build."""
from profile_frontend import once


def system(code):
    anchor="        while (in.peek(h, payload)) {\n            switch (h.type) {"
    return once(code,anchor,"""        while (in.peek(h, payload)) {
            if(h.type==gs::queue::kVblank) wrc_trace::vu.marker(h.arg0);
            switch (h.type) {""")


def vif(code):
    anchor="    const std::uint32_t wrap = vu_qwords(unit);"
    code=once(code,anchor,anchor+"""
    wrc_trace::Unpack record(unit==1 && !dry,cmd,data,unpack_words(cmd,u,num),addr,num,wl,cl,u.mode,u.mask,mem);""")
    # flush_vu consumes the previous start before changing the double buffer.
    anchor="        if (u.ofst != 0 && defer_enabled()) {"
    return once(code,anchor,"""        if(!c.dry) wrc_trace::vu.launch(address,u.top,u.itop,u.ofst!=0 && defer_enabled());
"""+anchor)


def vu_micro(code):
    anchor="    g_chaining = true;"
    code=once(code,anchor,anchor+"\n    wrc_trace::vu.begin(pc,g_top,g_itop);")
    anchor="    g_chaining = false;\n    finish_kick();"
    code=once(code,anchor,anchor+"\n    wrc_trace::vu.end();")
    args="g_top,g_itop,g_vu1.vi[15],g_vu1.vi[2],g_vu1_mem"
    anchor="                e.function(g_vu1, g_vu1_mem);"
    code=once(code,anchor,f"""                wrc_trace::vu.enter(g_vu1_entry,e.key,e.generation,0,{args});
"""+anchor)
    anchor="        const ProgramFn fn = lookup(pc);"
    code=once(code,anchor,anchor+f"""
        const auto& traced=g_entries[(pc & 16383u) >> 3];
        wrc_trace::vu.enter(pc&16383u,traced.key,traced.generation,fn?1:2,{args});""")
    code=once(code,"    g_pending_kick = address;","""    wrc_trace::vu.issue(address);
    g_pending_kick = address;""")
    anchor="    g_kicks[g_kick_count++ & 7u] = KickNote{first, count, g_trace_vu1_pc & 16383u, cut || !done};"
    return once(code,anchor,anchor+"\n    if(qwords==1024) wrc_trace::vu.deliver(first,count,done && !cut);")


def kernel(code,*,wire=False):
    # Retain the live fast path and its cache. Dual execution is local to the
    # selected windows; the scratch cache and counters never warm the live one.
    code=once(code,"#define CHECK_MESH 0","#define CHECK_MESH 1")
    start=code.index("#if CHECK_MESH",code.index("static void entry("))
    end=code.index("#endif",start)+len("#endif")
    test="""    if(wrc_trace::window(wrc_trace::vu.field)){
        static thread_local std::unique_ptr<MeshCache> scratch;
        const Stats saved=stats;
        scratch.swap(local);
        if((r.status&0xc0u)!=0xc0u || !check(r,mem) || stats.eligible!=saved.eligible+1)
            wrc_trace::vu.bad=true;
        else ++wrc_trace::vu.checked;
        scratch.swap(local);
        stats=saved;
    }"""
    if wire:
        test=once(test,"wrc_trace::window(wrc_trace::vu.field)",
                  "wrc_wire::mode==1 && wrc_wire::tx.chain && wrc_wire::window(wrc_wire::tx.field)")
        test=once(test,"wrc_trace::vu.bad=true;","++wrc_wire::tx.errors;")
        test=once(test,"wrc_trace::vu.checked","wrc_wire::span().dual")
    return code[:start]+test+code[end:]


def gif(code):
    anchor="void out(int path, const std::uint8_t *data, std::uint32_t qwc) {"
    code=once(code,anchor,anchor+"\n    if(path==1 && qwc) wrc_trace::vu.send(data,qwc);")
    anchor="void render(int path, const std::uint8_t *data, std::uint32_t qwc) {"
    code=once(code,anchor,anchor+"\n    wrc_trace::render.message(path,data,qwc);")
    anchor="        ++g_tags[path][p.flg];"
    return once(code,anchor,anchor+"\n        wrc_trace::render.gif(q.d[0],q.d[1]);")


def gs(code):
    anchor="        gs_probe::packet(h,payload);"
    return once(code,anchor,"        if(h.type==queue::kVblank) wrc_trace::render.marker(h.arg0);\n"+anchor)


def gpu(code):
    anchor="\n    b.prims.append(rec, kPrimWords);"
    code=once(code,anchor,"\n    wrc_trace::render.draw(st,b.prims.size()/kPrimWords,setup_index);"+anchor)
    anchor="    g_shape_params.push_back(param);"
    code=once(code,anchor,anchor+"""
    if(wrc_trace::window(wrc_trace::render.field)){
        auto& log=wrc_trace::render;
        const auto command=g_commands.size()-1;
        log.batches.push_back({log.field,g_serial,command,prims,b.setups.size()/kSetupWords,
            unsigned(job!=nullptr) | (native32<<1) | (native_tri<<2) | ((mip_offset!=0xffffffffu)<<3),0,0,0,0});
        if(!job) log.lists(g_serial,command,lists);
    }""")
    anchor="    wrc_matrix::lists(lists,true);"
    code=once(code,anchor,anchor+"\n    wrc_trace::render.lists(g_serial,job->command,lists);")
    anchor="    finish_tiles(true);  // the helper's lists go into the arena before it is measured, copied or uploaded"
    code=once(code,anchor,"""    const auto trace_start=wrc_trace::now();
"""+anchor+"""
    const std::size_t trace_raster=g_shape_params.size(),trace_words=g_arena.size(),trace_shapes=g_shapes.begin;""")
    anchor="    g_commands.clear();\n    g_command_info.clear();\n    ++g_serial;"
    start=code.index("    const auto trace_start=wrc_trace::now();")
    return code[:start]+once(code[start:],anchor,"""    wrc_trace::render.submit(g_serial,g_commands.size(),trace_raster,trace_words,trace_shapes,trace_start);
"""+anchor)


def host(code):
    anchor="    if(probeEnv && !wrc_matrix::report(true))"
    return once(code,anchor,'''    if(probeEnv && !wrc_trace::finish(rig::folder)) return "Invalid WRC trace";
'''+anchor)


def instrument(base,out):
    for edit in (system,vif,vu_micro,gs,gif,gpu,kernel,host):
        name=("game" if edit==host else edit.__name__)+".cpp"
        src=(base if edit in (system,vif,vu_micro) else out)/name
        (out/name).write_text('#include "wrc_trace.hpp"\n'+edit(src.read_text()))
