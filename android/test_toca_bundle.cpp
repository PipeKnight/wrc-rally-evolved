// Appended to the pinned stock DMA oracle by test_toca_bundle.py.
int main(){
    using namespace ps2;
    using namespace toca_bundle;
    original();
    assert(!separate(reinterpret_cast<U*>(g_vu1_mem+16),8,g_vu1_mem));
    assert(separate(reinterpret_cast<U*>(g_vu1_mem+16384),8,g_vu1_mem));
    std::vector<U> tape={
        0x01000103,0x03000008,0x02000040,0x04000002,0x20000000,0xffffff50,
        0x30000000,1,2,3,4,0x14000003,0x6C018000,5,6,7,8,0,0,0,0x17000000,
        0x6C010009,1,2,3,4,0x6C01000A,8,7,6,5,0x10000000,
        0x6C0103FE,9,10,11,12,0x6C0103FF,17,18,19,20,0x8700CAFE,
        0x6C018000,5,6,7,8,0,0x80000000,0,0x6C010009,1,2,3,4,0xEC01000A,8,7,6,5};
    auto vertex=[](std::vector<U>& v,U addr,U n,U color,U irq=0){
        const U uv=0x74000000|((n&255)<<16)|addr;
        v.push_back(uv);
        for(U i=0;i<2*n;++i) v.push_back(0x801040ffu+i);
        if(color){
            v.push_back(uv-0x06000000+1+(color==2 ? 0x4000 : 0));
            for(U i=0;i<n;++i) v.push_back(0x807fff00u+i);
        }
        v.push_back((uv-0x0C000000+2)|irq);
        for(U i=0;i<3*n;++i) v.push_back(0x40000000u+i);
    };
    for(U c=0;c<3;c++){
        vertex(tape,1012,4,c);
        vertex(tape,1013,4,c); // Wrap: the general decoder owns every last qword.
        vertex(tape,1,3,c,0x80000000);
        tape.push_back(0x17000000);
        vertex(tape,9,3,c);
    }
    for(U config:{0x05000002u,0x01000205u,0x20000000u}){
        tape.push_back(config);
        if(config==0x20000000) tape.push_back(0xFFFF0050);
        vertex(tape,9,3,2);
        tape.insert(tape.end(),{0x05000000,0x01000103});
    }
    tape.push_back(0x10000000);
    padded=pairs=signed_rgb=unsigned_rgb=no_rgb=vertices=0;
    vif::compare(tape,1);
    assert(padded && pairs && signed_rgb && unsigned_rgb && no_rgb && vertices);
    padded=pairs=signed_rgb=unsigned_rgb=no_rgb=vertices=0;
    vif::compare(tape,0);
    worker=true;
    vif::compare(tape,1);
    gs::queue::role()=gs::queue::Role::Vu;
    vif::compare(tape,1);
    gs::queue::role()=gs::queue::Role::Emulation;
    worker=false;
    assert(!(padded || pairs || signed_rgb || unsigned_rgb || no_rgb || vertices));
    // Exact-fit zero-encoded length, missing last word and malformed lookahead.
    for(U color=0;color<3;++color){
        std::vector<U> large={0x01000103,0x20000000,0xffffff50};
        vertex(large,256,256,color);
        for(auto split:{3u,4u,516u,517u,unsigned(large.size()-1)}){
            auto a=vif::drive(large,split,1,false);
            assert(a==vif::drive(large,split,1,true));
        }
        large.pop_back();
        assert(vif::drive(large,4,1,false)==vif::drive(large,4,1,true));
    }
    // Prove the decoder does not read a second or third header before it arrives.
    vif::Unit unit;
    unit.cycle=0x103; unit.mask=0xffffff50;
    vif::History history;
    std::uint64_t counts[128]={};
    std::vector<U> src;
    vertex(src,1,5,2);
    for(std::size_t n=1;n<src.size();++n){
        const std::vector<U> prefix(src.begin(),src.begin()+n);
        assert(!take(prefix.data(),n,0,unit,history,counts,g_vu1_mem,[]{std::abort();}));
    }
    for(U i:{0u,11u,17u}) for(U bit=0;bit<32;++bit){
        src[i]^=1u<<bit;
        if(i!=11 || bit!=14)
            assert(!take(src.data(),src.size(),0,unit,history,counts,g_vu1_mem,[]{std::abort();}));
        src[i]^=1u<<bit;
    }
}
