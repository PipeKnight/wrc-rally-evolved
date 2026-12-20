"""Expose the existing native 32-bit Vulkan pipelines on the Android overlay runtime."""
from pathlib import Path
import sys
def patch(text):
    if 'PS2_PILOT_NATIVE32' in text or 'g_raster_native32' not in text: return text
    anchor='if (g_intel_vulkan && scale == 1 && os::env("PS2_GS_NATIVE32") != "0" &&'
    if text.count(anchor)!=1: raise ValueError("Check native32 guard")
    choose="    const bool native_tri = native32 && g_raster_native_tri[0] && b.only_triangles && prims >= 64;"
    if text.count(choose)!=1: raise ValueError("Check native32 selection")
    text=text.replace(choose,choose+"""
    if(native32) {
        static std::uint64_t batches = 0, triangles = 0;
        triangles += native_tri ? prims : 0;
        if ((++batches % 4096u)==1u) std::fprintf(stderr,
            "[mobile32] field=%llu batches=%llu triangle_only=%llu\\n",
            static_cast<unsigned long long>(frame_count()),static_cast<unsigned long long>(batches),
            static_cast<unsigned long long>(triangles));
    }""")
    return text.replace(anchor,'if ((g_intel_vulkan || os::env("PS2_PILOT_NATIVE32") == "1") && scale == 1 && os::env("PS2_GS_NATIVE32") != "0" &&')
if __name__=="__main__":
    for directory in sys.argv[1:]:
        p=Path(directory)/"runtime/src/gs/gpu/gpu.cpp"
        original=p.read_text()
        updated=patch(original)
        if updated!=original: p.write_text(updated)
