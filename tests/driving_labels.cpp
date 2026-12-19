// Compile against the patched host include directory. No disc or SDL needed.
#include "keymap.hpp"
#include <cassert>
#include <string>
#include <utility>
int main() {
    keymap::PadButtons pad;
    assert(std::string(pad.driving_label(0)) == "Cross (gas)");
    assert(std::string(pad.driving_label(2)) == "Square (brake)");
    std::swap(pad.assignment[0], pad.assignment[2]);
    assert(std::string(pad.driving_label(2)) == "Cross (gas)");
    assert(std::string(pad.driving_label(0)) == "Square (brake)");
    assert(std::string(pad.target[0]) == "Cross" && std::string(pad.target[2]) == "Square");
    for (int i = 0; i < pad.count; ++i)
        if (i != 0 && i != 2) assert(pad.driving_label(i) == pad.target[i]);
}
