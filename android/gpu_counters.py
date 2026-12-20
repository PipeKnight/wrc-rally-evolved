"""Expose Vulkan timestamp coverage on the drawing thread in the private pilot."""
from pathlib import Path
import sys

def patch(source):
    def replace(key, value):
        nonlocal source
        if source.count(key)!=1: raise ValueError(f"Check GPU runtime anchor {key}")
        source=source.replace(key,value)
    if 'extern "C" bool pilot_gpu_counters' not in source:
        anchor="double busy_ms() {"
        replace(anchor, """// Query results are asynchronous and only sample compute passes.
extern "C" bool pilot_gpu_counters(std::uint64_t *ns, std::uint64_t *count, std::uint64_t *passes) {
    *ns=g_measured_ns;
    *count=g_measured;
    *passes=g_total_passes;
    return g_timestamps;
}

"""+anchor)
    if "pilot_timestamp_ns(" not in source:
        replace('#include <webgpu/wgpu.h>', '#include <webgpu/wgpu.h>\n#include <android/log.h>')
        anchor="WGPUQueue g_queue = nullptr;"
        replace(anchor,anchor+"""
double pilot_tick_ns = 0;
std::uint64_t pilot_timestamp_ns(std::uint64_t ticks) {
    return static_cast<std::uint64_t>(static_cast<double>(ticks) * pilot_tick_ns + 0.5);
}""")
        anchor="g_queue = wgpuDeviceGetQueue(g_device);"
        replace(anchor,anchor+"""
    pilot_tick_ns = g_timestamps ? wgpuQueueGetTimestampPeriod(g_queue) : 0;
    if (!(pilot_tick_ns > 0)) g_timestamps = false;
    __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","gpu_tick_ns=%.9g",pilot_tick_ns);""")
        replace("g_measured_ns += t[1] - t[0];","g_measured_ns += pilot_timestamp_ns(t[1] - t[0]);")
        for idx in ("n","i"):
            diff=f"t[{idx} * 2 + 1] - t[{idx} * 2]"
            replace(diff,"pilot_timestamp_ns("+diff+")")
    if source.count("pilot_timestamp_ns(")!=4 or "wgpuQueueGetTimestampPeriod(g_queue)" not in source:
        raise ValueError("Check Vulkan timing conversion before building")
    return source

def integrate(root):
    path=Path(root)/"runtime/src/gs/gpu/gpu.cpp"
    source=path.read_text()
    updated=patch(source)
    if source!=updated: path.write_text(updated)

if __name__=="__main__":
    for root in sys.argv[1:]:
        integrate(root)
