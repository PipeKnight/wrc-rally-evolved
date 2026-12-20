"""Select one private Android shader experiment on a pristine staged backend."""
from pathlib import Path
import sys
import mobile_fullrate
import mobile_pixel
import mobile_quad
import mobile_late
import mobile_native32

def prepare(shader, cpp, variant):
    if variant not in ("control","late","pixel","quad","native32"):
        raise ValueError(f"unknown raster variant {variant}")
    if "// Android coverage" not in shader:
        raise ValueError("apply native coverage first")
    current=("native32" if "PS2_PILOT_NATIVE32" in cpp else
             "quad" if "// Mobile coarse" in cpp and "// Mobile coarse" in shader else
             "pixel" if "// Mobile pixel accumulator" in shader else
             "late" if "// Mobile late material" in shader else "control")
    if current!=variant and current!="control":
        raise ValueError(f"found {current}, re-stage both gpu.cpp and gs.wgsl before {variant}")
    if ("// Mobile coarse" in cpp)!=("// Mobile coarse" in shader):
        raise ValueError("incomplete coarse shader staging")
    overlay = "g_raster_native32" in cpp
    if ("override MOBILE32:" in shader) != (current == "native32" and not overlay):
        raise ValueError("incomplete or mismatched native32 shader staging")
    if current==variant: return shader,cpp
    if variant=="native32":
        if "g_raster_native32" not in cpp: return mobile_fullrate.patch_main(shader,cpp)
        return shader,mobile_native32.patch(cpp)
    if "g_raster_native32" in cpp: raise ValueError("use native32 or control on overlay runtime")
    if variant=="late": return mobile_late.delay(shader),cpp
    result=mobile_pixel.accumulate(shader)
    if variant=="pixel": return result,cpp
    return mobile_quad.coarse(result),mobile_quad.integrate(cpp)

if __name__=="__main__":
    root=Path(sys.argv[1])/"runtime/src/gs/gpu"
    paths=[root/"gs.wgsl",root/"gpu.cpp"]
    initial=[f.read_text() for f in paths]
    updated=prepare(*initial,sys.argv[2])
    for f,old,new in zip(paths,initial,updated):
        if new!=old:f.write_text(new)
