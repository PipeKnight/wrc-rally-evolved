#include "mobile_layout.hpp"
#include "mobile_camera.hpp"
#include "mobile_project.hpp"
#include <cassert>
#include <limits>
using namespace mobile_layout;
int main() {
    constexpr unsigned n=24;
    std::vector<std::uint32_t> data(4*n);
    std::array<std::uint8_t,n*48> pkt{};
    for(unsigned i=0;i<n;++i) {
        const int x=(int(i)*115%31)-10,y=(int(i)*321%37)-17,z=int(i*i)%13;
        const std::int16_t p[4]={std::int16_t(x),std::int16_t(y),std::int16_t(z),0};
        std::memcpy(&data[4*i],p,8);
        float q=1.f/(64+z);
        const std::uint32_t xy[2]={std::uint32_t(32768+q*x*128),std::uint32_t(32768+q*y*128)};
        std::memcpy(pkt.data()+i*48+8,&q,4);
        std::memcpy(pkt.data()+i*48+32,xy,8);
    }
    Probe audit;
    mobile_camera::Probe scan;
    float regs[32][4]{};
    float mem[1024][4]{};
    auto* a=mem+7;
    a[0][0]=8; a[1][1]=8;
    a[2][0]=2048; a[2][1]=2048; a[2][3]=1;
    a[3][0]=131072; a[3][1]=131072; a[3][3]=64;
    for(unsigned i=0;i<53;i++)scan.start(regs,mem,true);
    a[3][3]=0; // A post-call write cannot change the captured matrix.
    scan.sample(data.data(),4*n,pkt.data(),n);
    assert(scan.examined==1 && scan.rows[39].both==1);
    auto& found=scan.depth[0][3][39];
    assert(found.n==1 && found.constant==1 && found.unit==1);
    for(unsigned i=0;i<53;i++)scan.start(regs,mem,true);
    scan.sample(data.data(),4*n,pkt.data(),n);
    assert(scan.examined==2 && scan.rows[39].match==1);
    assert(found.n==2 && found.constant==1);
    a[3][3]=64;
    for(unsigned i=0;i<3;i++)for(unsigned c=0;c<4;c++)a[i][c]*=4096;
    for(unsigned i=0;i<53;i++)scan.start(regs,mem,true,5);
    scan.sample(data.data(),4*n,pkt.data(),n);
    assert(scan.examined==3 && scan.rows[39].match==1);
    assert(scan.anyXY==1 && scan.fixed[39].both==1 && scan.relativeXY[2]==1);
    mobile_project::Stream predicted;
    mobile_project::Audit comparison;
    auto memory=reinterpret_cast<const std::uint8_t*>(mem);
    predicted.predict(data.data(),4*n,memory,7);
    assert(predicted.count==n);
    comparison.compare(predicted,pkt.data(),n);
    assert(comparison.perspective==1 && comparison.xy==1 && comparison.z0==1);
    predicted.predict(data.data(),4*n,memory,1021);
    assert(!predicted.count);
    predicted.predict(data.data(),4*n,memory,0);
    assert(!predicted.count);
    audit.sample(data,pkt.data(),n);
    auto& score=audit.scores[0];
    assert(score.solved==1 && score.projected==1 && !score.hits);
    assert(audit.scores[1].solved==0);
    audit.advance();
    pkt[2*48+32]^=64; // Holdout, same geometry but wrong projection
    audit.sample(data,pkt.data(),n);
    assert(score.hits==1 && score.solved==2 && score.projected==1);
    data[8]^=1;
    audit.sample(data,pkt.data(),n);
    assert(score.hits==1);
    const float bad=std::numeric_limits<float>::quiet_NaN();
    std::memcpy(pkt.data()+8,&bad,4);
    audit.sample(data,pkt.data(),n);
    audit.sample(data,nullptr,64);
    assert(score.eligible==3);
    audit.finish();
    assert(score.prev.empty() && score.cur.empty());
}
