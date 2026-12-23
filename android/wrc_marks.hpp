// Headless only. The plan indexes complete PATH1 packets in a validated PGS1
// stream. It never replaces GIF data or suppresses commands on a live route.
#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace wrc_marks {
using I=std::uint32_t;
using U=std::uint64_t;
inline constexpr I side=512, pixels=side*side;
inline std::ifstream plan;
inline std::ofstream images;
inline I first,end,arm,drop,field,remaining,mask,packets,planned,draws,selected,other;
inline bool active(){return field>=first && field<end;}
inline void require(bool ok){if(!ok) throw std::runtime_error("invalid WRC marker plan or target");}
template<std::size_t N> std::array<I,N> row(){
    std::array<I,N> h{};
    require(bool(plan.read(reinterpret_cast<char*>(h.data()),sizeof h)));
    return h;
}
inline void begin(const std::string& path,I from,I until){
    plan.open(path+"/wrc-mark-plan.bin",std::ios::binary);
    auto [magic,version,a,b,mode,bits,n,reserved]=row<8>();
    require(magic==0x31524b4d && version==1 && a>=from+4 && b<=until &&
            b==a+8 && mode<=2 && bits<=255 && (mode==2)==bool(bits) && n && !reserved);
    first=a;end=b;arm=mode;drop=bits;planned=n;
    images.open(path+"/wrc-marks.bin",std::ios::binary);
    require(bool(images));
}
inline void message(I path,I qwc){
    require(!remaining);
    mask=0;
    if(!active() || path!=1) return;
    auto [marker,size,count,bits]=row<4>();
    require(field==marker && size==qwc && bits<=255 && ++packets<=planned);
    remaining=count;
    mask=bits;
}
inline bool path_one=false;
inline void shape(I* rec,const I* setup){
    if(!active() || !path_one) return;
    require(remaining && !(rec[1]&0xffff0000u));
    --remaining;
    ++draws;
    if(!mask) return;
    // Restrict to the full-size CT32/Z32 scene, never the shadow maps,
    // packed halfwords or the final 16S scanout. Count every rejection.
    if(setup[1]!=64*32 || setup[2]!=8 || setup[3] || setup[5]!=192*32 ||
       setup[6]!=0x30 || (rec[3]&65535u)>=side || (rec[3]>>16)>=side){
        ++other;
        return;
    }
    ++selected;
    rec[1]|=(mask<<16) | ((mask&drop)?0x80000000u:0);
}
void target(std::vector<I>& words);
inline void save(const std::vector<I>& vram){
    require(!remaining && vram.size()==1048576);
    std::vector<I> words;
    target(words);
    require(words.size()==pixels);
    I h[]={0x314d5257,field,arm,drop,packets,draws,selected,other};
    images.write(reinterpret_cast<const char*>(h),sizeof h);
    images.write(reinterpret_cast<const char*>(words.data()),pixels*4);
    // Pages 0..63: PSMCT16S scanout. Pages 64..191: the scene before
    // scanout; pages 192..319: depth. Each starts at an 8 KiB boundary.
    images.write(reinterpret_cast<const char*>(vram.data()),320*8192);
    require(bool(images));
}
inline void finish(){
    images.close();
    require(images && !remaining && packets==planned && selected && plan.peek()==EOF && !plan.bad());
    std::fprintf(stderr,"[wrc-marks] first=%u end=%u arm=%u drop=%u packets=%u draws=%u selected=%u other=%u invalid=0\n",
                 first,end,arm,drop,packets,draws,selected,other);
}
}
