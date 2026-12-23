// Private first-difference probes. A sweep flushes after every GIF/picture;
// verify the two adjacent prefixes again without intervening readbacks.
#pragma once
#include <cstdint>
#include <cstring>
#include <fstream>
#include <vector>

class GsPrefix {
    std::ofstream out;
    std::vector<std::uint8_t> previous;
public:
    bool start(const std::string& path){
        out.open(path,std::ios::binary);
        return bool(out);
    }
    bool append(std::uint32_t command,const void* source,bool final){
        constexpr unsigned size=4194304,page=4096;
        const auto* data=static_cast<const std::uint8_t*>(source);
        const bool first=previous.empty();
        if(first) previous.resize(size);
        auto word=[&](std::uint32_t x){out.write(reinterpret_cast<const char*>(&x),4);};
        word(command);
        for(unsigned i=0;i<size;i+=page){
            if(!first && !std::memcmp(data+i,previous.data()+i,page)) continue;
            word(i);
            out.write(reinterpret_cast<const char*>(data+i),page);
            std::memcpy(previous.data()+i,data+i,page);
        }
        word(~0u);
        if(final) out.close();
        return bool(out);
    }
};
