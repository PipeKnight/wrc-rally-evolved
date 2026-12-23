// Included inside the private replay namespace. The normal PGS1 scanner runs
// before this hook. The staged queue consumer is inserted by the host builder.
static void consume(const Header& h,const Byte* payload){
    switch(h.type){
@wire_case@
    default: throw std::runtime_error("expected a GIF packet");
    }
}

static std::ifstream inputs;
static std::ofstream states;
static I window_first,packets_seen;

static void inspect_wire(const Header& h,const Byte* p){
    using namespace wrc_wire;
    if(h.arg0!=1 || marker-window_first>=8){
        gif::render(h.arg0,p,h.arg1);
        return;
    }
    I plan[3];
    check(bool(inputs.read(reinterpret_cast<char*>(plan),sizeof plan)) &&
          plan[0]==marker && plan[1]==h.arg1,"PATH1 ordinal mismatch");
    tx.field=rx.field=marker;
    bool posted=false;
    if(plan[2]){
        const auto n=plan[2];
        check(n>=2 && n<=64 && h.arg1==5+3*n,"invalid object");
        alignas(16) Byte src[16+64*32];
        check(bool(inputs.read(reinterpret_cast<char*>(src),16+32*n)),"short object");
        if(mode){
            const auto* object=reserve(src,n);
            check(object,"SS1 reservation failed");
            issue(object,p);
            posted=deliver(p,h.arg1,[&](const Run* run,I size){
                auto compact=h;
                compact.arg0=kMeshRun;
                compact.bytes=size;
                // Materialize the byte-queue copy rather than aliasing a Run.
                alignas(16) Byte payload[sizeof(Run)];
                std::memcpy(payload,run,size);
                consume(compact,payload);
            });
        }
    }
    if(!posted) gif::render(1,p,h.arg1);
    // Include all paths, both scanner and renderer cursors, all tag and
    // register-write counters, and the complete named vertex state.
    ps2::state::Writer w;
    w.set_version(11);
    gif::state(w);
    gif::host_tags(w);
    w.pod(gs::g_writes);
    w.pod(gs::g_setup_generation);
    w.pod(gs::g_primitives);
    w.pod(cbp0);
    w.pod(cbp1);
    const auto at=w.out.size();
    w.pod(gs::g_state);
    registers(w.out.data()+at);
    Byte digest[SHA256_DIGEST_LENGTH];
    SHA256(w.out.data(),w.out.size(),digest);
    states.write(reinterpret_cast<const char*>(digest),sizeof digest);
    ++packets_seen;
}

static void open_wire(){
    window_first=range.first==14300 ? 14320 : range.first;
    inputs.open("plan.bin",std::ios::binary);
    states.open("states.bin",std::ios::binary);
    check(inputs && states,"missing PATH1 plan or state output");
}

static void close_wire(){
    states.close();
    check(packets_seen && states && inputs.peek()==EOF && !inputs.bad(),"incomplete PATH1 plan");
    std::fprintf(stderr,"[host-wire] first=%u paths=%u\n",window_first,packets_seen);
}
