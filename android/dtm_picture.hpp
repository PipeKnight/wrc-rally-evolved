// Included only in the Linux GS unit with every Vulkan dispatch enabled.
// A digest per section keeps the 1,700-picture differential below 1 MiB per arm.
#include <openssl/sha.h>
#include <array>

namespace {
std::string dtm_digest(const void* ptr,std::size_t n){
    std::array<unsigned char,32> bytes{};
    if(!SHA256(static_cast<const unsigned char*>(ptr),n,bytes.data())) std::abort();
    const char* digits="0123456789abcdef";
    std::string result;
    for(auto byte:bytes){
        result+=digits[byte>>4];
        result+=digits[byte&15];
    }
    return result;
}
}

void dtm_picture(unsigned f,const ps2::gs::DisplayRegs& regs){
    std::vector<std::uint32_t> vram,palette;
    std::uint32_t scale=0;
    ps2::gs::gpu::read_state(vram,scale,palette);
    if(scale!=1 || vram.size()!=1048576 || palette.size()!=512) std::abort();
    std::array<unsigned char,sizeof(ps2::gs::State)> state;
    std::memcpy(state.data(),&ps2::gs::g_state,state.size());
    gs_probe::registers(state.data());
    std::printf("P %u %llu %s %s %s %s\n",f,
                (unsigned long long)ps2::gs::primitives_drawn(),
                dtm_digest(&regs,sizeof regs).c_str(),dtm_digest(state.data(),state.size()).c_str(),
                dtm_digest(vram.data(),vram.size()*4).c_str(),dtm_digest(palette.data(),palette.size()*4).c_str());
}

void dtm_closing_state(){
    // Take the normal queue barrier while the renderer is still servicing kState.
    auto state=gs_probe::snapshot();
    if(state.size()<=8393869) std::abort();
    gs_probe::registers(state.data()+8);
    std::printf("E %zu %s\n",state.size(),dtm_digest(state.data(),state.size()).c_str());
    if(std::fflush(stdout)) std::abort();
}
