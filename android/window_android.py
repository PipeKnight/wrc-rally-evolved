"""Adapt only the private Android staging tree. Never edit the desktop backend."""
from pathlib import Path
import sys

def integrate(engine):
    directory=Path(engine)/"runtime/src/gs/gpu"
    h=directory/"gpu.hpp"
    c=directory/"gpu.cpp"
    header=h.read_text()
    source=c.read_text()
    if "void drop_android_surface()" in source and "void drop_android_surface()" in header:
        return
    if "Win32, Metal }" not in header or "bool attach_surface(" not in header:
        raise ValueError("SurfaceTarget layout changed")
    header=header.replace("Win32, Metal }","Win32, Metal, Android }").replace("bool attach_surface(","void drop_android_surface();\nbool attach_surface(")
    begin=source.index("bool attach_surface(const SurfaceTarget &target) {")
    end=source.index("#elif defined(_WIN32)",begin)
    source=source[:begin]+"""
void drop_android_surface() {
    if (!g_surface) return;
    post::drain();
    wgpuSurfaceUnconfigure(g_surface);
    wgpuSurfaceRelease(g_surface);
    g_surface=nullptr;
    if(g_blit_group) wgpuBindGroupRelease(g_blit_group);
    if(g_blit_params) wgpuBufferRelease(g_blit_params);
    if(g_blit) wgpuRenderPipelineRelease(g_blit);
    if(g_blit_layout) wgpuBindGroupLayoutRelease(g_blit_layout);
    g_blit_group=nullptr;
    g_blit_params=nullptr;
    g_blit=nullptr;
    g_blit_layout=nullptr;
}
"""+source[begin:end]+"""#elif defined(__ANDROID__)
    if(target.kind!=SurfaceTarget::Android || !target.surface || !target.width || !target.height) return false;
    WGPUSurfaceSourceAndroidNativeWindow window=WGPU_SURFACE_SOURCE_ANDROID_NATIVE_WINDOW_INIT;
    window.window=target.surface;
    sd.nextInChain=&window.chain;
"""+source[end:]
    c.write_text(source)
    h.write_text(header)

if __name__=="__main__":
    for directory in sys.argv[1:]:
        integrate(directory)
