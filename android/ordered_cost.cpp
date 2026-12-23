// Host-only analysis of a verified PGL1 stream. Coverage counts are estimates
// before Z, alpha and masks, never used to decide GPU correctness.
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <vector>

using U=std::uint32_t;
using Record=std::array<U,28>;
using Setup=std::array<U,40>;
using Mip=std::array<U,8>;
static_assert(std::endian::native==std::endian::little && sizeof(float)==4);

static void check(bool valid){
    if(!valid) throw std::runtime_error("inconsistent PGL1 records");
}

template<class T>
static std::vector<T> load(std::istream& in,U count){
    std::vector<T> out(count);
    if(count) check(bool(in.read(reinterpret_cast<char*>(out.data()),sizeof(T)*count)));
    return out;
}

static bool covers(const Record& p,U x,U y){
    U xy=x|(y<<16);
    if(((xy-p[2])|(p[3]-xy))&0x80008000u) return false;
    if((p[1]&255)==1) return true;
    float dx[3],dy[3];
    for(int i=0;i<3;++i){
        dx[i]=std::bit_cast<float>(p[4+i*2])-float(x);
        dy[i]=std::bit_cast<float>(p[5+i*2])-float(y);
    }
    float inv=std::bit_cast<float>(p[10]);
    for(int i=0;i<3;++i){
        int j=(i+1)%3,k=(i+2)%3;
        float w=(dx[j]*dy[k]-dx[k]*dy[j])*inv;
        if(!(w>0 || (w==0 && (p[27]&(1u<<i))))) return false;
    }
    return true;
}

int main(int argc,char** argv){
    check(argc==2);
    std::ifstream in(argv[1],std::ios::binary);
    check(bool(in));
    std::cout<<"field index prims setups tiles entries mobile mip snapshot triangles sprites"
               " hits box_only sparse full rounds longest decoded textured blended zwrite alpha level_words"
               " ct32 ct24 t8 t4 other bilinear covered overdraw first formats flags tex_prims\n";
    while(in.peek()!=EOF){
        auto [magic,field,index,np,ns,nt,ne,nw,mobile,mip,side,snap]=load<std::array<U,12>>(in,1)[0];
        check(magic==0x314c4750 && field>=8700 && field<8708 && index<2048 && mobile<=1 && mip<=1 &&
              side==8 && np && np<=65536 && ns && ns<=65536 && nt<=65536 && ne<=1u<<25 &&
              ne>=nt && nw==nt*2+2+(ne+1)/2);
        auto records=load<Record>(in,np);
        auto setups=load<Setup>(in,ns);
        auto levels=load<Mip>(in,mip?ns:0);
        auto lists=load<U>(in,nw);
        U tri=0,empty=0,sparse=0,full=0,longest=0,rounds=0,tex_prims=0,covered=0;
        std::uint64_t hits=0,decoded=0,textured=0,blended=0,zwrite=0,alpha=0,lod=0;
        std::uint64_t ct32=0,ct24=0,t8=0,t4=0,other=0,bilinear=0;
        for(auto& p:records){
            check(p[0]<ns && (p[1]&255)<=1 && (p[2]&65535)<=(p[3]&65535) &&
                  (p[2]>>16)<=(p[3]>>16) && !(p[3]&0xf800f800u));
            tri+=(p[1]&255)==0;
            tex_prims+=(setups[p[0]][0]&2)!=0;
        }
        const auto& base=setups.front();
        const U formats=base[3]|(base[14]<<8)|(base[6]<<16);
        for(const auto& s:setups){
            for(U key:{1,2,3,5,6}) check(s[key]==base[key]);
            if(mobile) check(s[3]==0 && (s[6]==0x30 || s[6]==0x31));
            if(s[0]&2) check((s[15]&255)<=10 && (s[15]>>8)<=10);
        }
        std::set<U> seen;
        check(!lists[1] && !lists[nt*2] && lists[nt*2+1]==ne);
        for(U t=0;t<nt;++t){
            U tile=lists[2*t],from=lists[2*t+1],end=lists[2*t+3];
            check(seen.insert(tile).second && from<end && end<=ne && (tile&65535)<256 && (tile>>16)<256);
            longest=std::max(longest,end-from);
            std::array<U,64> depth{};
            U prev=0;
            for(U j=from;j<end;++j){
                U idx=(lists[2*nt+2+j/2]>>((j&1)*16))&65535;
                check(idx<np && (j==from || idx>prev));
                prev=idx;
                auto& p=records[idx];
                auto& s=setups[p[0]];
                U count=0;
                for(U i=0;i<64;++i){
                    if(!covers(p,(tile&65535)*8+i%8,(tile>>16)*8+i/8)) continue;
                    ++depth[i];
                    ++count;
                }
                empty+=!count;
                sparse+=count>0 && count<=4;
                full+=count==64;
                hits+=count;
                if(s[0]&2){
                    textured+=count;
                    if(s[24]!=0xffffffff) decoded+=count;
                    if(mip && levels[p[0]][0]) lod+=count;
                    if(s[0]&16384) bilinear+=count;
                    switch(s[14]){
                        case 0: ct32+=count; break;
                        case 1: ct24+=count; break;
                        case 0x13: t8+=count; break;
                        case 0x14: t4+=count; break;
                        default: other+=count; break;
                    }
                }
                if(s[0]&8) blended+=count;
                if((s[0]&(32|512))==512) zwrite+=count;
                if(s[0]&64) alpha+=count;
            }
            rounds+=*std::max_element(depth.begin(),depth.end());
            covered+=std::count_if(depth.begin(),depth.end(),[](U d){return d!=0;});
        }
        std::cout<<field<<' '<<index<<' '<<np<<' '<<ns<<' '<<nt<<' '<<ne<<' '<<mobile<<' '<<mip<<' '
                 <<snap<<' '<<tri<<' '<<np-tri<<' '<<hits<<' '<<empty<<' '<<sparse<<' '<<full<<' '
                 <<rounds<<' '<<longest<<' '<<decoded<<' '<<textured<<' '<<blended<<' '<<zwrite<<' '
                 <<alpha<<' '<<lod<<' '<<ct32<<' '<<ct24<<' '<<t8<<' '<<t4<<' '<<other<<' '<<bilinear
                 <<' '<<covered<<' '<<hits-covered<<' '<<records[0][1]<<' '<<formats<<' '<<base[0]<<' '<<tex_prims<<'\n';
    }
    check(in.eof());
}
