// Included in the private copy of gif.cpp after GsSink. A plan describes
// the walk, not the vertex data: all operands come from the live packet.
struct PlanSink : GsSink {
    using U=std::uint64_t;
    using I=std::uint32_t;
    static void emit(U code){
        floor_probe::ops.put(code,floor_probe::marker,"op");
    }
    void tag(const Path& p,const Reg128& q){
        emit(1u+(p.flg<<8));
        GsSink::tag(p,q);
    }
    void packed(I reg,const Reg128& q){
        emit(2u+(reg<<8));
        GsSink::packed(reg,q);
    }
    void packed_run(const std::uint8_t* d,I n,U regs,I nreg,I reg){
        emit(3u+(reg<<8)+(nreg<<16)+(U(n)<<32));
        emit(regs);
        GsSink::packed_run(d,n,regs,nreg,reg);
    }
    void reglist(I reg,U value){
        emit(4u+(reg<<8));
        GsSink::reglist(reg,value);
    }
    void image(const std::uint8_t* d,I n){
        emit(5u+(U(n)<<32));
        GsSink::image(d,n);
    }
    static bool replay(GsSink& sink,const std::uint8_t* d,I words){
        auto& stream=floor_probe::ops;
        const U bytes=U(words)*16;
        U cursor=0;
        while(stream.pos<stream.v.size()){
            const auto code=stream.v[stream.pos++];
            if(!code) return (cursor+15)/16==words;
            const I kind=code&255,reg=(code>>8)&255,nreg=(code>>16)&255,n=code>>32;
            if(kind!=4) cursor=(cursor+15)&~U(15);
            U width=kind==4?8:(kind==3 || kind==5)?U(n)*16:16;
            if(!width || cursor+width>bytes || reg>15) return false;
            const auto* src=d+cursor;
            cursor+=width;
            Reg128 q{};
            switch(kind){
            case 1: {
                if(reg>3) return false;
                Path p{};
                p.flg=reg;
                std::memcpy(&q,src,16);
                sink.tag(p,q);
                break;
            }
            case 2:
                std::memcpy(&q,src,16);
                sink.packed(reg,q);
                break;
            case 3:
                if(nreg>16 || reg>=nreg || stream.pos>=stream.v.size()) return false;
                sink.packed_run(src,n,stream.v[stream.pos++],nreg,reg);
                break;
            case 4:
                std::memcpy(&q,src,8);
                sink.reglist(reg,q.d[0]);
                break;
            case 5: sink.image(src,n); break;
            default: return false;
            }
        }
        return false;
    }
};
