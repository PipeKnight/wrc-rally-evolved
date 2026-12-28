"""Small adapters for both pinned mobile runtimes, generated only in the build tree."""
from pathlib import Path
import sys
import profile_strip
from profile_frontend import once

def indexed_dispatch(code):
    # ps2nr already checks the instance before revalidating a fixed module.
    ready = """if (std::any_of(g_instances.begin(), g_instances.end(), [&](const Instance &i) { return i.module == &m; })) continue;
                if (!loaded_at(m, m.fixed_base)) continue;"""
    if code.count(ready) == 1 and code.count("if (m.fixed_base && pc - m.fixed_base < m.size) {") == 1:
        return code
    # Already in-place instances ran in_place() just above. A second full check
    # here used to discard the result whether it passed or failed. Check identity
    # first. Never reuse a previous positive content check after a write.
    return once(code,'''if (m.fixed_base && pc - m.fixed_base < m.size && loaded_at(m, m.fixed_base)) {
                if (std::any_of(g_instances.begin(), g_instances.end(), [&](const Instance &i) { return i.module == &m; })) continue;''',
    '''if (m.fixed_base && pc - m.fixed_base < m.size) {
                if (std::any_of(g_instances.begin(), g_instances.end(), [&](const Instance &i) { return i.module == &m; })) continue;
                if (!loaded_at(m, m.fixed_base)) continue;''')

def indexed_gpu(code):
    # ps2nr can share a partial picture only when its decoded rows cover
    # the request. The pilot's whole-texture index cannot express that.
    if (code.count("if (!same_key(o, w)) continue;") == 1 and
            code.count("if (d.v0 <= req_v0 && req_v1 <= d.v1)") == 1 and
            code.count("w[24] = d.offset - (d.v0 << tw);") == 1):
        return code
    code=once(code,"    static const int kKey[] = {12, 13, 14, 15, 16, 17, 20, 22};",
              "    static mobile_decode::Index lookup;\n    lookup.reset(setups);")
    code=once(code,'''        bool shared = false;
        for (const Decode &d : g_assigned) {
            const std::uint32_t *o = b.setups.data() + d.setup * kSetupWords;
            bool same = (o[0] & 32768u) == (w[0] & 32768u);
            for (int k : kKey) same = same && o[k] == w[k];
            if (same) {
                w[24] = d.offset;
                shared = true;
                break;
            }
        }
        if (shared) continue;''',
        '''        std::uint32_t slot=0;
        const auto match=lookup.find(b.setups.data(),kSetupWords,w,g_assigned,slot);
        if(match!=mobile_decode::Index::empty) {
            w[24]=b.setups[match*kSetupWords+24];
            continue;
        }''')
    if code.count('g_assigned.push_back(')!=3: raise ValueError("review setup assignment")
    code=code.replace("g_assigned.push_back(", "lookup.insert(slot,i); g_assigned.push_back(")
    return '#include "mobile_decode.hpp"\n'+code

def texture_budget(code):
    # Test-only tuning at device initialization. Retain the original default.
    code=once(code,"constexpr std::uint32_t kCachedOrder = 23;","std::uint32_t kCachedOrder = 23;")
    code=once(code,"constexpr std::uint32_t kCachedWords = 1u << kCachedOrder;","std::uint32_t kCachedWords = 1u << kCachedOrder;")
    code=once(code,"g_space[kCachedOrder + 1];","g_space[25];")
    anchor="    const std::uint64_t decoded_words = static_cast<std::uint64_t>(kCachedWords)"
    return once(code,anchor,r'''    kCachedOrder=23;
    if (const char* budget=std::getenv("PS2_PILOT_TEXTURE_MIB"); budget && !g_tex_overrides_enabled) {
        WGPULimits capacity=WGPU_LIMITS_INIT;
        const auto limit=wgpuDeviceGetLimits(g_device,&capacity)==WGPUStatus_Success
            ? std::min(capacity.maxBufferSize,capacity.maxStorageBufferBindingSize) : 0;
        if(std::strcmp(budget,"64")==0 && (std::uint64_t(1u<<24)+kDecodedWords)*4<=limit)
            kCachedOrder=24;
        if(std::strcmp(budget,"16")==0) kCachedOrder=22;
        std::fprintf(stderr,"[texture-budget] MiB=%u\\n",1u<<(kCachedOrder-18));
    }
    kCachedWords=1u<<kCachedOrder;
'''+anchor)

def generate(base,out,game):
    profile_strip.generate(base,out,game)
    (out/"gpu.cpp").write_text(texture_budget(indexed_gpu((base/"gs/gpu/gpu.cpp").read_text())))
    (out/"dispatch.cpp").write_text(indexed_dispatch((base/"dispatch.cpp").read_text()))

if __name__=="__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
