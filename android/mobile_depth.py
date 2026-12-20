"""Opt-in mobile D32Float trial. Keep separate from exact GS and installation builds."""
from pathlib import Path
import sys
import mobile_batch
from profile_frontend import once

def depth(hw,vs,sync):
    # PS2 Z32 has the full uint range. Never just turn on the route with
    # the 24-bit clamp. 2^-32 maps representable depths linearly and exactly.
    hw=once(hw,"if (zte && s[6] != 0x31","if (zte && s[6] != 0x30 && s[6] != 0x31")
    hw=once(hw,"std::min(s[23], 0xFFFFFFu)","s[23]")
    hw=once(hw,"std::min(b.setups[static_cast<std::size_t>(r[0]) * kSetupWords + 23], 0xFFFFFFu)",
               "b.setups[static_cast<std::size_t>(r[0]) * kSetupWords + 23]")
    hw=once(hw,"std::clamp(z, 0.0, zmax) / 16777216.0","std::clamp(z, 0.0, zmax) / (zmax>16777215.0 ? 4294967296.0 : 16777216.0)")
    hw=once(hw,"    if (const std::string fb = os::env(\"PS2_GPU_HW_FEEDBACK\");",
               '    std::fprintf(stderr,"[mobile-z] D32Float trial for Z32\\n");\n    if (const std::string fb = os::env("PS2_GPU_HW_FEEDBACK");')
    vs=once(vs,"    return f32(raw & 0xFFFFFFu) / 16777216.0;",
            """    if (t.tf.mask == 0xFFFFFFFFu) { return f32(raw) / 4294967296.0; }
    return f32(raw & 0xFFFFFFu) / 16777216.0;""")
    # Guard the conversion first. 0xFFFFFFFF rounds to 2^32 as f32.
    sync=once(sync,"    store(l, 0u, min(u32(clamp(d * 16777216.0, 0.0, 16777215.0)), l.mask));",
              """    if (l.mask == 0xFFFFFFFFu) {
        var raw = 0xFFFFFFFFu;
        if (d < 1.0) { raw = u32(max(d, 0.0) * 4294967296.0); }
        store(l, 0u, raw);
        return;
    }
    store(l, 0u, min(u32(clamp(d * 16777216.0, 0.0, 16777215.0)), l.mask));""")
    hw=once(hw,"    if (g_async_pipes) load_pipeline_keys();","""    if (g_async_pipes) {
        const auto before=std::chrono::steady_clock::now();
        load_pipeline_keys();
        std::fprintf(stderr,"[warmup] recipes=%zu elapsed_ms=%.3f\\n",g_pipes_known.size(),
            std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-before).count());
    }""")
    return hw,vs,sync

def generate(base,out,game):
    mobile_batch.generate(base,out,game)
    gpu=base/"gs/gpu"
    hw,vs,sync=depth(*[(gpu/file).read_text() for file in ("hwdraw.cpp","hwdraw.wgsl","hwdraw_sync.wgsl")])
    (out/"hwdraw.cpp").write_text(hw)
    for name,sym,shader in (("hw_wgsl","kHwShader",vs),("hw_sync_wgsl","kHwSyncShader",sync)):
        if ')WGSL"' in shader:raise ValueError("unexpected shader delimiter")
        (out/(name+".cpp")).write_text(f'extern const char {sym}[];\nconst char {sym}[] = R"WGSL({shader})WGSL";\n')

if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
