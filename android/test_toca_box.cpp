// Compare the schedule against the original registration for arbitrary
// registers, masked lanes, VI wrap, stopped calls and all input exponents.
#include "toca_box.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>

void register_mobile_vu();
void register_leaf_vu();
void toca_leaf_report(bool);

namespace {
using namespace toca_box;
bool halt=false;
unsigned polls=0;
using Id=std::pair<int,std::uint64_t>;
std::map<Id,vu::ProgramFn> programs[2];
unsigned arm=0;
vu::ProgramFn stock,candidate;
U seed=0x5e3a0421u;
U random_word(){
    seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;
    return seed;
}
void check(bool ok,const char* why){
    if(!ok){ std::fprintf(stderr,"box: %s at seed %08x\n",why,seed); std::exit(2); }
}
void arithmetic(v4u a,v4u b){
    auto product=mul(a,b),sum=add(a,b),difference=sub(a,b);
    for(unsigned j=0;j<4;++j){
        check(product[j]==fp::mul(a[j],b[j]),"product");
        check(sum[j]==fp::add(a[j],b[j]),"sum");
        check(difference[j]==fp::sub(a[j],b[j]),"difference");
    }
    Vu0Regs reg{};
    Reg128 value{};
    vstore(value,a);
    flags(reg,value,15);
    check(mac(bits(a))==reg.mac && __builtin_reduce_or(bits(a))==(reg.status&15),"flags");
}
}

namespace ps2::vu {
bool stopped(){++polls;return halt;}
void interpret(int,U){check(false,"escape");}
void kick(int,U){check(false,"unexpected GIF");}
bool toca_efu_enabled(){check(false,"unexpected EFU");return true;}
U entry(){check(false,"unexpected entry");return 0;}
U top(){check(false,"unexpected TOP");return 0;}
void register_programs(const Program* p,U n){
    for(U i=0;i<n;++i){
        Id id{p[i].unit,p[i].key};
        check(p[i].function && programs[arm].emplace(id,p[i].function).second,"registration");
    }
}
}

static void compare(const ps2::Vu0Regs& input){
    ps2::Vu0Regs expected,actual;
    std::memcpy(&expected,&input,sizeof input);
    std::memcpy(&actual,&input,sizeof input);
    std::uint8_t a[4096]{},b[4096]{};
    polls=0;
    stock(expected,a);
    check(polls==1,"stock stop checks");
    candidate(actual,b);
    check(polls==2 && !std::memcmp(a,b,sizeof a),"candidate stop checks or memory");
    if(std::memcmp(&actual,&expected,sizeof actual)){
        for(unsigned i=0;i<sizeof actual;++i){
            auto x=reinterpret_cast<unsigned char*>(&expected)[i],y=reinterpret_cast<unsigned char*>(&actual)[i];
            if(x!=y) std::fprintf(stderr,"byte %u: %02x vs %02x\n",i,x,y);
        }
        check(false,"final register state");
    }
}

int main(){
    register_mobile_vu();
    arm=1;
    register_leaf_vu();
    const Id selected{0,BOX_KEY};
    check(programs[0].size()==BOX_PROGRAMS && programs[1].size()==BOX_PROGRAMS &&
          programs[0].count(selected),"incomplete dispatch tables");
    for(auto [id,fn]:programs[0]){
        check(programs[1].count(id) && (fn!=programs[1].at(id))==(id==selected),"unrelated program");
    }
    stock=programs[0].at(selected);
    candidate=programs[1].at(selected);
    unsigned pairs=0;
    for(U ea=0;ea<256;ea++) for(U eb=0;eb<256;eb++) for(U n=0;n<8;n++){
        auto x=(ea<<23)|(random_word()&0x7fffffu);
        auto y=(eb<<23)|(random_word()&0x7fffffu);
        U edge[]={0,1,2,0x3fffff,0x400000,0x7ffffd,0x7ffffe,0x7fffff};
        v4u a{x,x|fp::kSign,(ea<<23)|edge[n],(ea<<23)|edge[7-n]|fp::kSign};
        v4u b{y,y|fp::kSign,(eb<<23)|edge[7-n]|fp::kSign,(eb<<23)|edge[n]};
        arithmetic(a,b);
        arithmetic(a,a^vsplat(n&1?fp::kSign:0));
        pairs+=8;
    }
    Vu0Regs r{};
    halt=true;
    compare(r);
    halt=false;
    compare(r);
    for(U n=0;n<8192;++n){
        for(unsigned off=0;off<sizeof r;off+=4){
            U v=random_word();
            if(n&1) v=(v&0x807fffffu)|((119+n%17)<<23);
            std::memcpy(reinterpret_cast<char*>(&r)+off,&v,sizeof v);
        }
        r.status=n;
        if(n%3==0) r.vi[0]=0;
        compare(r);
    }
    struct Record { U magic,field; std::uint64_t call; Vu0Regs r; };
    static_assert(sizeof(Record)==624);
    Record record{};
    U prev=5099;
    std::uint64_t last=0;
    for(U i=0;i<BOX_RECORDS;++i){
        check(std::fread(&record,sizeof record,1,stdin)==1 && record.magic==0x31584f42 &&
              record.field>prev && record.field<9000 && record.call<BOX_CALLS &&
              (i?record.call>last:!record.call),"wrong corpus");
        compare(record.r);
        prev=record.field;
        last=record.call;
    }
    check(std::getc(stdin)==EOF && !std::ferror(stdin),"trailing corpus");
    std::printf("box pairs=%u states=8194 records=%u\n",pairs,unsigned(BOX_RECORDS));
    toca_leaf_report(true);
}
