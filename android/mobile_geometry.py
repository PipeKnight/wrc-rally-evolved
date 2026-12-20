"""Join the Android geometry worker before draining the Vulkan queue."""
from pathlib import Path
import sys

def integrate(text):
    if 'pilot_end_geometry' in text: return text
    start=text.index('void run_vu_thread() {')
    end=text.index('void post_present()',start)
    part=text[start:end]
    anchor='        out.flush();\n        const auto start = std::chrono::steady_clock::now();'
    if part.count(anchor)!=1: raise ValueError("Check VU worker flush")
    part=part.replace(anchor,'''        out.flush();
        // The guest has stopped producing. Do not lose the last VIF/GIF
        // packets if they arrived between the loop's final peek and flush.
        if (pilot_vu_drain.load(std::memory_order_acquire) && in.empty()) return;
        const auto start = std::chrono::steady_clock::now();''')
    return text[:start]+'''static std::atomic<bool> pilot_vu_drain{false};
extern "C" void pilot_end_geometry() {
    pilot_vu_drain.store(true, std::memory_order_release);
}
''' +part+text[end:]

if __name__=="__main__":
    for directory in sys.argv[1:]:
        p=Path(directory)/"runtime/src/system.cpp"
        original=p.read_text()
        updated=integrate(original)
        if updated!=original: p.write_text(updated)
