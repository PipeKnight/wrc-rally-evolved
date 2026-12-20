"""Add an opt-in single-tap sampler for the Android pilot's 1x Vulkan renderer."""
from pathlib import Path
import sys

def integrate(text):
    if 'PS2_MOBILE_POINT' in text: return text
    anchor="    source.code = shader_text.empty() ? view(kGsShader) : WGPUStringView{shader_text.data(), shader_text.size()};"
    if text.count(anchor)!=1: raise ValueError("Check shader module creation")
    return text.replace(anchor,anchor+"""
    // Select before shader compilation, not at every fragment. Keep the
    // normal renderer for overrides, non-native scales and external shaders.
    std::string mobile_point;
    if (shader_text.empty() && g_scale == 1 && !g_live && !g_tex_overrides_enabled &&
        os::env("PS2_MOBILE_POINT") == "1") {
        mobile_point = kGsShader;
        const auto fn = mobile_point.find("fn sample(s: Setup, uin:");
        const auto begin = mobile_point.find('{',fn);
        const auto end = mobile_point.find("\\n}",begin);
        if (end != std::string::npos) {
            mobile_point.replace(begin+1, end-begin-1,
                " return fetch(s, i32(floor(uin)), i32(floor(vin)), k);");
            source.code = WGPUStringView{mobile_point.data(),mobile_point.size()};
            std::fprintf(stderr,"[gpu] Mobile point sampling at 1x\\n");
        }
    }""")

if __name__=="__main__":
    for directory in sys.argv[1:]:
        path=Path(directory)/"runtime/src/gs/gpu/gpu.cpp"
        original=path.read_text()
        updated=integrate(original)
        if updated!=original: path.write_text(updated)