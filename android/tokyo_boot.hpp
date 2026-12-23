// The selector and the translated executable may have different regions.
// The local build has already compared the complete ELF against its runner.
#pragma once
#include "ps2/disc.hpp"
#include <cerrno>
#include <unistd.h>

namespace tokyo {
template<std::size_t N,class Match>
bool choose(int fd,std::uint64_t size,std::string& path,std::vector<std::uint8_t>& elf,
            const char* boot,const char* program,unsigned length,
            const char* const (&archives)[N],Match matches) {
    auto file=path.substr(path.find_last_of("/\\:")+1);
    file.resize(file.find(';')==std::string::npos ? file.size() : file.find(';'));
    if(file!=boot) return false;
    for(auto key:archives) {
        const auto item=ps2::disc::find(key);
        if(!item || item->directory || !item->size ||
           std::uint64_t(item->sector)*2048+item->size>size) return false;
    }
    if(file!=program) {
        if(!matches(elf,true)) return false;
        const auto item=ps2::disc::find(program);
        if(!item || item->directory || item->size!=length) return false;
        const std::uint64_t offset=std::uint64_t(item->sector)*2048;
        if(offset+length>size) return false;
        elf.resize(length);
        for(std::size_t done=0;done<length;) {
            auto n=pread(fd,elf.data()+done,length-done,offset+done);
            if(n<0 && errno==EINTR) continue;
            if(n<=0) return false;
            done+=n;
        }
        path=std::string("cdrom0:\\")+program+";1";
    }
    return elf.size()==length && matches(elf,false);
}
}
