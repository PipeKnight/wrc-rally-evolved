// Keep absolute addresses inside the process. The signal handler only copies
// registers. All loader lookups, strings and output happen outside sampling.
#pragma once
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <link.h>

namespace toca_origins {
using Address=std::uintptr_t;
static_assert(std::atomic<Address>::is_always_lock_free);

struct Outside {
    std::atomic<Address> pc{0};
    std::atomic<unsigned> link{0};

    void capture(Address at,Address lr,Address base,Address lo,Address hi){
        pc.store(at,std::memory_order_relaxed);
        const auto call=lr-base-4;
        link.store(call>=lo && call<hi && !(call&3) ? unsigned(call):0u,std::memory_order_relaxed);
    }
};

// Only these literal labels may leave the process. Unknown mappings and
// unknown exports remain separate from any candidate return instruction.
constexpr const char* libraries[]={
    "libc.so","libm.so","libdl.so","liblog.so","libc++.so","libc++_shared.so",
    "libandroid.so","libaaudio.so","libaudioclient.so","libbinder.so","libutils.so",
    "libvulkan.so","vulkan.adreno.so","libGLESv2_adreno.so","libEGL.so","libgui.so",
    "libart.so","libbase.so","libsync.so","libnativewindow.so","[vdso]","linker64"
};
constexpr const char* exports[]={
    "memcpy","__memcpy_chk","memmove","memset","memcmp","memchr","strlen","strcmp",
    "pthread_getspecific","pthread_setspecific","pthread_self","pthread_once",
    "pthread_mutex_lock","pthread_mutex_unlock","pthread_cond_signal","pthread_cond_wait",
    "pthread_cond_broadcast","pthread_cond_timedwait","sched_yield","sched_getcpu",
    "gettid","getpid","clock_gettime","__kernel_clock_gettime","clock_nanosleep","nanosleep",
    "read","write","pread64","lseek","fread","open","close","ioctl","syscall",
    "malloc","calloc","realloc","free","posix_memalign","getenv","__errno",
    "sinf","cosf","sincosf","sqrtf","powf","floorf","truncf","fmodf","ldexpf",
    "AAudioStream_write","AAudioStream_getTimestamp","AAudioStream_getXRunCount",
    "vkQueueSubmit","vkQueuePresentKHR","vkAcquireNextImageKHR","vkWaitForFences"
};

template<std::size_t N>
inline const char* known(const char* name,const char* const (&labels)[N]){
    if(name) for(const auto* label:labels) if(!std::strcmp(name,label)) return label;
    return "-";
}

struct Segment {
    Address begin,end;
    const char* library;
};
struct Snapshot {
    Segment data[1024]{};
    unsigned n=0;
    static int add(dl_phdr_info* info,std::size_t,void* context){
        auto& self=*static_cast<Snapshot*>(context);
        const char* path=info->dlpi_name ? info->dlpi_name : "";
        const char* slash=std::strrchr(path,'/');
        const char* name=known(slash ? slash+1:path,libraries);
        for(unsigned j=0;j<info->dlpi_phnum;++j){
            const auto& ph=info->dlpi_phdr[j];
            if(ph.p_type!=PT_LOAD || !(ph.p_flags&PF_X) || !ph.p_filesz) continue;
            const Address first=info->dlpi_addr+ph.p_vaddr;
            if(self.n==1024 || first<info->dlpi_addr || first+ph.p_filesz<=first) return 1;
            self.data[self.n++]={first,first+ph.p_filesz,name};
        }
        return 0;
    }
    bool take(){ return !n && !dl_iterate_phdr(add,this) && n; }
    const Segment* find(Address pc) const {
        const Segment* hit=nullptr;
        for(unsigned i=0;i<n;++i) if(pc>=data[i].begin && pc<data[i].end){
            if(hit) return nullptr;
            hit=&data[i];
        }
        return hit;
    }
};
inline Snapshot before,after;

inline const char* library(Address pc){
    const auto* a=before.find(pc);
    const auto* b=after.find(pc);
    if(!a || !b || a->begin!=b->begin || a->end!=b->end || std::strcmp(a->library,b->library)) return "-";
    return a->library;
}

inline bool emit(const Outside& sample,unsigned thread,unsigned index){
    const auto pc=sample.pc.load();
    if(!pc || (pc&3)) return false;
    const char* lib=library(pc);
    const char* symbol="-";
    Dl_info info{};
    if(*lib!='-' && dladdr(reinterpret_cast<const void*>(pc),&info) && info.dli_saddr &&
       after.find(reinterpret_cast<Address>(info.dli_saddr))==after.find(pc))
        symbol=known(info.dli_sname,exports);
    return std::fprintf(stderr,"[outside] %u %u %s %s %x\n",thread,index,lib,symbol,sample.link.load())>0;
}
}
