// Compile against the same SDL2 headers as the host. All motor calls are
// intercepted. This test never opens hardware or needs an SDL library.
#define SDL_MAIN_HANDLED
#include "ps2/os.hpp"
#include <SDL.h>
// Input and focus are simulated as well.
namespace wheel {
struct Device {
    SDL_Joystick *handle = nullptr;
};
static Device device;
static struct {
    int map[4]{};
} active;
static int step = -1;
static bool armed = true;
static Device *find(int) { return &device; }
static bool connected() { return device.handle != nullptr; }
} // namespace wheel
static SDL_Window *focus = nullptr;
#define SDL_GetKeyboardFocus() focus
#include <cstdio>
#include <cstdlib>

static int checks, opens, runs, updates, stops, destroys, closes, refs, level;
static bool supported = true, failUpdate = false;
static void check(bool ok) {
    ++checks;
    if (!ok) {
        std::fprintf(stderr, "motor check %d failed\n", checks);
        std::exit(1);
    }
}
static int update(SDL_HapticEffect *fx) {
    check(fx->type == SDL_HAPTIC_CONSTANT && fx->constant.length == 80);
    check(fx->constant.direction.type == SDL_HAPTIC_CARTESIAN && fx->constant.direction.dir[0] == 1);
    level = fx->constant.level;
    ++updates;
    return failUpdate ? -1 : 0;
}
#define SDL_InitSubSystem(s) (++refs, 0)
#define SDL_QuitSubSystem(s) (--refs)
#define SDL_HapticOpenFromJoystick(j) (++opens, reinterpret_cast<SDL_Haptic *>(j))
#define SDL_HapticQuery(d) (supported ? SDL_HAPTIC_CONSTANT : 0)
#define SDL_HapticNewEffect(d, f) (check((f)->constant.level == 0), 5)
#define SDL_HapticUpdateEffect(d, i, f) update(f)
#define SDL_HapticRunEffect(d, i, n) (++runs, 0)
#define SDL_HapticStopEffect(d, i) (++stops, 0)
#define SDL_HapticDestroyEffect(d, i) (++destroys)
#define SDL_HapticClose(d) (++closes)
#define SDL_GetError() "simulated driver error"
#define SDL_SetError(s) (void)0
#include "wheel_force.hpp"

int main(int argc, char **argv) {
    namespace usb = ps2::wheel_usb;
    ps2::os::set_env("PS2_PAD_PROFILE", "wheel");
    const bool low = argc == 2 && std::string(argv[1]) == "1";
    if (argc == 2 && !low) {
        ps2::os::set_env("PS2_WHEEL_FFB", argv[1]);
        const auto text = wheel_force::status();
        check(text.find(std::string(argv[1]) == "trace" ? "USB trace" : "Input only") != std::string::npos);
        check(!opens && !runs);
        return 0;
    }
    ps2::os::set_env("PS2_WHEEL_FFB", low ? "1" : "5");
    const int peak = low ? 327 : 1638;
    ps2::os::set_env("PS2_WHEEL_FFB_INVERT", "0");
    auto &m = wheel_force::motor;
    auto *handle = reinterpret_cast<SDL_Joystick *>(&opens);
    m.arm(handle);
    check(!opens && !refs);
    usb::ready = true;
    supported = false;
    m.arm(handle);
    check(!m.device && !refs && closes == 1 && !runs);
    check(wheel_force::status().find("driver error") != std::string::npos);
    supported = true;
    m.arm(handle);
    check(m.device && refs == 1 && !runs);
    auto t = m.started;
    usb::output = usb::sample(t, 127);
    m.drive(t + 1);
    check(!runs);
    usb::output = usb::sample(t + 5, 127);
    m.drive(t + 5);
    check(runs == 1 && level == peak);
    m.drive(t + 20);
    check(runs == 1);
    m.drive(t + 41);
    check(runs == 2 && updates == 1);
    usb::output = usb::sample(t + 43, -127);
    m.drive(t + 43);
    check(runs == 3 && level == -peak);
    m.drive(t + 244);
    check(stops == 1 && !m.last);
    usb::silence();
    m.drive(t + 245);
    check(!m.device && !refs && destroys == 1);
    usb::ready = true;
    m.arm(handle);
    failUpdate = true;
    usb::output = usb::sample(m.started + 2, 80);
    m.drive(m.started + 2);
    check(!m.device && !refs && destroys == 2 && runs == 3);
    failUpdate = false;
    wheel::device.handle = handle;
    focus = reinterpret_cast<SDL_Window *>(&runs);
    SDL_Event e{};
    e.type = SDL_KEYDOWN;
    e.key.keysym.scancode = SDL_SCANCODE_F7;
    wheel_force::poll(focus, false, 0xc000, 255, 140, 200);
    check(usb::input == usb::axes(1023, 140, 200));
    check(wheel_force::event(e, focus, false) && !m.device);
    check(wheel_force::status().find("Release pedals") != std::string::npos);
    wheel_force::poll(focus, false, 0, 255, 0, 0);
    check(wheel_force::event(e, focus, false) && !m.device);
    check(wheel_force::status().find("Center wheel") != std::string::npos);
    wheel_force::poll(focus, false, 0, 128, 255, 255);
    check(usb::input == usb::axes(511, 0, 0));
    check(wheel_force::event(e, focus, true) && !m.device);
    check(wheel_force::event(e, focus, false) && m.device);
    check(wheel_force::status().find("waiting for effect") != std::string::npos);
    usb::output = usb::sample(m.started, 127);
    m.drive(m.started + 1);
    check(runs == 3 && !m.last);
    usb::output = usb::sample(m.started + 1, 0);
    m.drive(m.started + 1);
    check(runs == 3 && !m.last);
    usb::output = usb::sample(m.started + 1, 60);
    m.drive(m.started + 2);
    check(runs == 4 && level == (low ? 154 : 774));
    SDL_Event lost{};
    lost.type = SDL_WINDOWEVENT;
    lost.window.event = SDL_WINDOWEVENT_FOCUS_LOST;
    wheel_force::event(lost, focus, false);
    check(!m.device && !refs && destroys == 3);
    check(wheel_force::event(e, focus, false) && m.device);
    wheel_force::poll(focus, true, 0xc000, 255, 140, 200);
    check(!m.device && usb::input == usb::axes(511, 0, 0));
    check(wheel_force::event(e, focus, false) && m.device);
    lost.type = SDL_JOYDEVICEREMOVED;
    wheel_force::event(lost, focus, false);
    check(!m.device && !refs);
    check(wheel_force::event(e, focus, false) && m.device);
    check(wheel_force::event(e, focus, false) && !m.device && !refs);
    std::printf("%d motor checks passed\n", checks);
}
