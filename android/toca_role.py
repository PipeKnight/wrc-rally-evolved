"""Specialize the serial producer's VIF1 and render-ring role queries."""
from pathlib import Path

from pilot_manifest import file_hash
from profile_frontend import once
from toca_group import QUEUE


SRC=Path(__file__).resolve().parent
ENGINE={"gs/"+k:v for k,v in QUEUE.items()}
ENGINE.update({"vif.cpp":"132b7b452aa3b96496481d1471e50441e7f702649d751f1142fbfdb186ca5186",
               "system.cpp":"f8491d57f0986375cb761b472494188f81047d80346631d23ef87a229b34ed2c"})


def vif(code):
    head="bool on_vu_thread() { return gs::queue::role() == gs::queue::Role::Vu; }"
    if code.count("gs::queue::vu_active()")!=2: raise ValueError("review VIF1 shadow decisions")
    code=code.replace("gs::queue::vu_active()","has_vu_worker()")
    code=once(code,head,r"""namespace serial=gs::queue::serial_role;
bool on_vu_thread() {
    if (!serial::enabled) return gs::queue::role() == gs::queue::Role::Vu;
#ifdef TOCA_ROLE_SHADOW
    if (gs::queue::role() == gs::queue::Role::Vu) std::abort();
    ++serial::roles;
#endif
    return false;
}
bool has_vu_worker() {
    if (!serial::enabled) return gs::queue::vu_active();
#ifdef TOCA_ROLE_SHADOW
    if (gs::queue::vu_active()) std::abort();
    ++serial::active;
#endif
    return false;
}""")
    head="    if (shadow(unit)) gs::queue::vu().post(gs::queue::kVif1, count, 0, words, count * 4);"
    return once(code,head,"""    if (serial::enabled && unit==1) {
        ++serial::transfers;
        serial::words+=count;
    }
"""+head)


def queue(code):
    head="Ring &outbox() {"
    code=once(code,head,r"""namespace serial_role {
static bool running=false;
void begin(bool use) {
    if (running || !g_render.active() || !g_render.empty() || g_vu.active() || g_role!=Role::Emulation)
        std::abort();
    running=true;
    transfers=words=gifs=0;
    enabled=use;
}
void finish() {
    if (!running || !g_render.empty() || g_vu.active() || g_role!=Role::Emulation) std::abort();
    std::fprintf(stderr,"[toca-role] %u %llu %llu %llu\n",unsigned(enabled),transfers,words,gifs);
    enabled=running=false;
}
}

"""+head+"""
    if (serial_role::enabled) {
#ifdef TOCA_ROLE_SHADOW
        if (g_role==Role::Emulation && g_vu.active()) std::abort();
        ++serial_role::boxes;
#endif
        return g_render;
    }""")
    head="void Ring::start(std::size_t capacity) {"
    code=once(code,head,head+"""
    // Both rings are started by the producer, before the respective thread.
    if (serial_role::running && this==&g_vu) std::abort();""")
    head="outbox().post(type, arg0, arg1, data, bytes);"
    return once(code,head,"""
    if (serial_role::enabled && type==kGif && arg0>=1 && arg0<=3 && bytes && bytes==16ull*arg1)
        ++serial_role::gifs;
    """+head)


def generate(base,work,*,shadow=False):
    if any(file_hash(base/name)!=h for name,h in ENGINE.items()): raise ValueError("different queue or VIF1 lifecycle")
    prefix=('#define TOCA_ROLE_SHADOW\n' if shadow else '')+'#include "toca_role.hpp"\n'
    source=work/"vif.cpp" if shadow else base/"vif.cpp"
    (work/"vif.cpp").write_text(prefix+vif(source.read_text()))
    (work/"queue.cpp").write_text(prefix+queue((base/"gs/queue.cpp").read_text()))
    return work/"queue.cpp"


def instrument(work):
    from toca_frontend import host,instrument as census
    files=census(work)
    unit=generate(host.BASE,work,shadow=True)
    main=work/"main.cpp"
    head="    ps2::start_render_thread();"
    code=once(main.read_text(),head,head+"""
    if(geometry::enabled) std::abort();
    ps2::gs::queue::serial_role::begin(true);""")
    head="        toca_frontend::boundary(f);"
    code=once(code,head,head+r"""
        if(f%100==0){
            namespace counts=ps2::gs::queue::serial_role;
            std::fprintf(stderr,"[role-check] %u %llu %llu %llu %llu %llu %llu\n",
                         unsigned(f),counts::transfers,counts::words,counts::gifs,
                         counts::roles,counts::active,counts::boxes);
        }""")
    head="    render.join();"
    code=once(code,head,head+"\n    ps2::gs::queue::serial_role::finish();")
    main.write_text('#define TOCA_ROLE_SHADOW\n#include "toca_role.hpp"\n'+code)
    return [*files,unit]


def receipt(log,enabled,counts):
    lines=[line for line in log.splitlines() if line.startswith("[toca-role]")]
    expected=tuple(counts) if enabled else (0,0,0)
    if (type(enabled)!=bool or len(expected)!=3 or enabled and not 0<expected[0]<=expected[1] or
            enabled and expected[2]<=0 or lines!=["[toca-role] "+" ".join(map(str,(int(enabled),*expected)))]):
        raise ValueError("wrong serial role or workload")
    return dict(zip(("transfers","words","gifs"),expected))


def coverage(log,blocks,geometry):
    """Reconcile every shadow decision with the independent render consumer."""
    lines=[line for line in log.splitlines() if line.startswith("[role-check]")]
    rows=[sum(map(int,s.split()[2:5])) for s in geometry.splitlines()[:-2]]
    if not blocks or len(rows)!=100*len(blocks): raise ValueError("wrong role check extent")
    prior=[0]*6
    checks=[]
    names=("transfers","words","gifs","roles","active","boxes")
    for i,(line,b) in enumerate(zip(lines,blocks,strict=True)):
        tag,end,*raw=line.split()
        totals=list(map(int,raw))
        delta=[a-z for a,z in zip(totals,prior,strict=True)]
        n,words,gifs,roles,active,boxes=delta
        # The first present has no preceding blank. The final blank
        # follows the last producer boundary and is checked by geometry.
        if (tag!="[role-check]" or int(end)!=b["first"]+100 or not 0<n<=words or
                not n<=min(roles,active) or boxes!=gifs+200-(i==0) or
                not gifs or gifs!=sum(rows[100*i:100*i+100])):
            raise ValueError("different role, VIF1 or GIF checks")
        prior=totals
        checks.append(dict(first=b["first"],**dict(zip(names,delta))))
    receipt(log,True,prior[:3])
    return dict(blocks=checks,**dict(zip(names,prior)))
