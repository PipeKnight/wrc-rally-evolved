"""Keep slow guest interpretation available for unrecorded stage overlay entries."""
from pathlib import Path
from relink_ee import instrument
import sys

def integrate(root):
    path = Path(root) / "runtime/src/dispatch.cpp"
    source = path.read_text()
    if "[offline-ee] entry" in source:
        return
    original = 'std::fprintf(stderr, "[offline-ee] entry 0x%08X\\n", pc);'
    replacement = '__android_log_print(ANDROID_LOG_INFO,"PS2Pilot","[offline-ee] entry 0x%08X",pc);'
    modified = instrument(source)
    if modified.count(original) != 1:
        raise ValueError("Check fallback log format")
    path.write_text("#include <android/log.h>\n" + modified.replace(original, replacement))

if __name__ == "__main__":
    integrate(sys.argv[1])
