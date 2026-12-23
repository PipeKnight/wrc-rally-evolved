// Exercise the staged ISO index, BOOT2 parser and mobile selector on the real local DVDs.
#include "tokyo_boot.hpp"
#include <cassert>
#include <fcntl.h>
#include <fstream>
#include <iterator>

using Bytes=std::vector<std::uint8_t>;
Bytes load(const char* path) {
    std::ifstream input(path,std::ios::binary);
    assert(input);
    return Bytes(std::istreambuf_iterator<char>(input),{});
}

int main(int argc,char** argv) {
    assert(argc==12);
    const char* boot=argv[1];
    const char* program=argv[2];
    const char* archives[]={argv[3],argv[4],argv[5]};
    const auto reference=load(argv[6]);
    const auto loader=load(argv[7]);
    assert(!reference.empty() && !loader.empty());
    for(int i=8;i<argc;++i) {
        int fd=open(argv[i],O_RDONLY);
        assert(fd>=0);
        auto size=lseek(fd,0,SEEK_END);
        assert(size>0);
        assert(ps2::disc::open("local.iso",size,[fd](std::uint64_t off,void* out,std::size_t n)->std::size_t {
            auto got=pread(fd,out,n,off);
            assert(got>=0);
            return got;
        }));
        std::string path,reason;
        Bytes elf;
        assert(ps2::disc::read_boot_elf(path,elf,reason));
        auto attempt=[&](const auto& files,const Bytes& cached,std::uint64_t capacity) {
            auto image=elf;
            auto name=path;
            bool ok=tokyo::choose(fd,capacity,name,image,boot,program,reference.size(),files,
                [&](const Bytes& bytes,bool stub){ return bytes==(stub ? loader : cached); });
            if(ok) assert(name==std::string("cdrom0:\\")+program+";1" && image==reference);
            return ok;
        };
        assert(attempt(archives,reference,size)==(i==8));
        if(i==8) {
            for(auto offset:{reference.size()/2,reference.size()-1}) {
                Bytes wrong=reference;
                wrong[offset]^=1;
                assert(!attempt(archives,wrong,size));
            }
            if(std::string(boot)!=program) {
                elf.back()^=1;
                assert(!attempt(archives,reference,size));
                elf.back()^=1;
            }
            for(auto& file:archives) {
                auto saved=file;
                file="NO-SUCH-FILE.TST";
                assert(!attempt(archives,reference,size));
                file=saved;
            }
            assert(!attempt(archives,reference,2048));
        }
        close(fd);
    }
    std::printf("%s -> %s: %zu exact bytes, 3 wrong DVDs, 2 modified cores, 3 missing files and short media rejected\n",
                boot,program,reference.size());
}
