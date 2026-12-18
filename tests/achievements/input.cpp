#define SDL_MAIN_HANDLED
#include <SDL.h>
#include "ps2/system.hpp"
#include "ra_ui.hpp"
#include <cassert>
#include <cstring>

namespace ps2 {
Options g_options{};
std::uint8_t g_ram[kRamSize]{};
std::uint8_t g_spr[kScratchpadSize]{};
}

int main() {
    SDL_SetMainReady();
    assert(SDL_Init(SDL_INIT_VIDEO) == 0);
    SDL_Event e{};
    auto key = [&](SDL_Scancode code) {
        e = {};
        e.type = SDL_KEYDOWN;
        e.key.keysym.scancode = code;
        assert(ra::event(e, false));
    };
    auto input = [&](const char* text) {
        e = {};
        e.type = SDL_TEXTINPUT;
        std::strcpy(e.text.text, text);
        assert(ra::event(e, false));
    };
    auto start = [&] {
        key(SDL_SCANCODE_F10);
        assert(ra::editing());
        input("Test");
        key(SDL_SCANCODE_RETURN);
        input("sample");
        key(SDL_SCANCODE_BACKSPACE);
        auto msg = ra::notice();
        assert(msg.find("sampl") == std::string::npos && msg.find("*****") != std::string::npos);
    };
    start();
    key(SDL_SCANCODE_ESCAPE);
    assert(!ra::editing() && ra::secret.empty() && !ra::session.active);
    start();
    e = {};
    e.type = SDL_WINDOWEVENT;
    e.window.event = SDL_WINDOWEVENT_FOCUS_LOST;
    assert(!ra::event(e, false) && !ra::editing() && ra::secret.empty());
    start();
    ps2::achievements_restored = true;
    key(SDL_SCANCODE_RETURN);
    assert(ra::session.active && !ra::editing() && ra::secret.empty());
    ra::tick();
    assert(!ra::session.active && ra::session.password.empty());
    SDL_Quit();
    puts("PASS SDL");
}
