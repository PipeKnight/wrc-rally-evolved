"""Use the existing held render ring for regular serial GIF traffic in a private pilot."""
from pathlib import Path

from pilot_manifest import file_hash
from profile_frontend import once


SRC=Path(__file__).resolve().parent
QUEUE={"queue.cpp":"68ec1fa4c8953c7f4b28546d552fe5bf16239379e5055ef94741a07a72f8433e",
       "queue.hpp":"faa90b0023c93eed179af3cbc8774564f7233a80cfb70acefe1bb60653254e53"}
DECL="""namespace ps2::gs::queue::group {
void begin(bool);
void flush();
void finish();
}
"""


def generate(base,work):
    root=base/"gs"
    if any(file_hash(root/k)!=h for k,h in QUEUE.items()): raise ValueError("different render ring")
    code=(root/"queue.cpp").read_text()
    a="void Ring::post(Type type, std::uint32_t arg0, std::uint32_t arg1, const void *data, std::uint32_t bytes) {"
    code=once(code,a,r'''namespace group {
// Producer-owned, from start_render_thread until the joined final drain.
static bool enabled=false;
static unsigned long long gifts=0, payload=0, publications=0, forced=0, wake_only=0;
static_assert(Ring::kBatchBytes==16384);
void begin(bool on){
    if(!g_render.active() || g_vu.active() || g_role!=Role::Emulation || !g_render.empty()) std::abort();
    enabled=on;
    if(on) g_render.set_wake_bytes(65536);
}
void flush(){
    if(enabled) g_render.flush();
}
void finish(){
    if(g_vu.active() || !g_render.empty() || g_role!=Role::Emulation) std::abort();
    std::fprintf(stderr,"[toca-group] %u 16384 65536 %llu %llu %llu %llu %llu\n",
                 unsigned(enabled),gifts,payload,publications,forced,wake_only);
    enabled=false;
}
}

'''+a+r'''
    if(group::enabled && this==&g_render){
        // No tickets, PATH1 end markers, loans or synchronous messages.
        // Always release the preceding tail before posting such a request.
        if(type==kGif && arg0>=1 && arg0<=3 && bytes && bytes==16ull*arg1 && !lender_){
            hold();
            ++group::gifts;
            group::payload+=bytes;
        }else if(holding_) flush();
    }''')
    a="    const std::uint64_t before = published_;"
    code=once(code,a,a+"""
    if(group::enabled && this==&g_render){
        ++group::publications;
        group::forced+=force;
        group::wake_only+=write_==before;
    }""")
    path=work/"queue.cpp"
    path.write_text(code)
    return path


def instrument(work):
    from toca_frontend import host,instrument as census
    files=census(work)
    path=work/"main.cpp"
    a="    ps2::start_render_thread();"
    code=once(path.read_text(),a,a+"""
    if(geometry::enabled) std::abort();
    ps2::gs::queue::group::begin(true);""")
    code=once(code,"    drain=true;","    ps2::gs::queue::group::flush();\n    drain=true;")
    code=once(code,"    render.join();","    render.join();\n    ps2::gs::queue::group::finish();")
    path.write_text(DECL+code)
    return [*files,generate(host.BASE,work)]


def receipt(log,enabled,counts):
    line,=[s for s in log.splitlines() if s.startswith("[toca-group]")]
    tag,on,batch,wake,*fields=line.split()
    gifts,payload,publications,forced,wake_only=map(int,fields)
    if (type(enabled)!=bool or tag!="[toca-group]" or on!=str(int(enabled)) or
            (batch,wake)!=("16384","65536") or (gifts,payload)!=(tuple(counts) if enabled else (0,0)) or
            min(publications,forced,wake_only)<0 or forced>publications or wake_only>publications or
            (not 0<publications-wake_only<=publications<gifts//10 if enabled else publications!=0)):
        raise ValueError("wrong ring, GIF workload or incomplete batching")
    return dict(gifts=gifts,payload=payload,publications=publications,forced=forced,wake_only=wake_only)
