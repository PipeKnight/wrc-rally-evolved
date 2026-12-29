// Starts the graphics card part of the runtime as the game does, without a game. Its log says which API and which shader compiler it took.
// Built and read by Test-GraphicsStart.ps1.
#include "gs/gpu/gpu.hpp"

#include <cstdio>
#include <cstdlib>

int main() {
    const bool ready = ps2::gs::gpu::init(ps2::gs::gpu::Mode::primary);
    std::fprintf(stderr, "graphics start: %s\n", ready ? "ready" : "no card");
    std::fflush(stderr);
    std::_Exit(ready ? 0 : 1);  // a thread may still build the programs for mipmaps
}
