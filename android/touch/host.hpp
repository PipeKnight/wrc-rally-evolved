// The touch controls of every Android build: GT3 Revisited's gesture logic between the Activity's touches
// (UI thread) and the emulated pad (guest thread, once per field).
#pragma once
#include "gt3/base/config.h"
#include "gt3/input/touch_controls.h"
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <string>
#include <string_view>
#include <vector>

namespace mobile {
// What the controls press in each game. Keys and defaults: gt3/input/touch_controls.cpp, build_layout.
inline std::vector<gt3r::TouchBinding> bindings(std::string_view game);
// Places that keep a game's own instruments free, for "clear = on" in the [touch] section. Syntax: TouchPlacement.
struct Place { const char *key, *where; };
inline std::vector<Place> clear_places(std::string_view game);

class Touch {
public:
    explicit Touch(std::string_view game) : Touch(game, bindings(game)) {}
    Touch(std::string_view game, std::vector<gt3r::TouchBinding> buttons) : game(game) {
        gt3r::TouchConfig config;
        config.steering = gt3r::TouchConfig::Steering::Drag;
        config.look = false;               // the games use the right stick for other things
        controls.configure(config);
        controls.bind(std::move(buttons));
        controls.set_layout(gt3r::TouchLayout::Menu);
        controls.note_touch();
    }
    // [touch] section, see TouchConfig. Missing keys keep the defaults above.
    void configure(const std::string &text) {
        std::lock_guard hold(lock);
        settings = text;
        apply();
    }
    // 360 units are the height of the view. The picture is 4:3 in its middle.
    void screen(float width, float height, float left, float top, float right, float bottom) {
        if (width <= 0 || height <= 0) return;
        std::lock_guard hold(lock);
        scale = 360 / height;
        const float side = (width * scale - 480) / 2;
        origin = side > 0 ? side : 0;
        controls.set_game_area(480, 360);
        controls.set_screen(-origin, 0, width * scale - origin, 360);
        edge = left * scale, ceiling = top * scale;
        controls.set_insets(left * scale, top * scale, right * scale, bottom * scale);
        apply();                           // whether there are strips beside the picture is known now
    }
    void driving(bool on) {
        std::lock_guard hold(lock);
        flip(on);
    }
    enum Action { Down, Move, Up, Cancel, OtherInput };
    void event(int action, int id, float x, float y, float pressure) {
        std::lock_guard hold(lock);
        x = x * scale - origin, y *= scale;
        if (action == Down && controls.visible()) {
            const auto s = switcher();
            if (x >= s.x - 6 && x < s.x + s.w + 6 && y < s.y + s.h + 8) {
                flip(controls.layout() != gt3r::TouchLayout::Driving);
                return;
            }
        }
        switch (action) {
        case Down: controls.finger_down(gt3r::u64(id), x, y, pressure); break;
        case Move: controls.finger_move(gt3r::u64(id), x, y, pressure); break;
        case Up: controls.finger_up(gt3r::u64(id)); break;
        case Cancel: controls.release_all(); break;
        case OtherInput: controls.note_other_input(); break;
        }
    }
    void tilt(float radians) {
        std::lock_guard hold(lock);
        roll = radians;
    }
    // Once per field of the guest.
    gt3r::PadState poll() {
        const auto now = std::chrono::steady_clock::now();
        const double dt = last == decltype(last){} ? 0 : std::chrono::duration<double>(now - last).count();
        last = now;
        std::lock_guard hold(lock);
        controls.update(dt < 0.25 ? dt : 0.25, roll);
        const auto pad = controls.pad();
        steers = controls.visible() && controls.layout() == gt3r::TouchLayout::Driving;
        // Pause leads to the game's menu, so its buttons come up as the finger lifts.
        const bool start = steers && pad.down(gt3r::PadButton::Start);
        if (paused && !start && steers) flip(false), steers = false;
        else paused = start;
        return pad;
    }
    bool steering() const { return steers; }   // guest thread, after poll()

    // For the view: 13 numbers per control in pixels, and one label per line.
    std::vector<float> widgets(std::string &labels) {
        std::lock_guard hold(lock);
        std::vector<float> out;
        if (!controls.visible()) return out;
        using W = gt3r::TouchControls::Widget;
        for (const W &w : controls.widgets()) {
            if (w.hidden) continue;
            const auto px = [&](float x) { return (x + origin) / scale; };
            const auto len = [&](float v) { return v / scale; };
            const float row[] = {float(w.kind), float(w.shape), px(w.x), len(w.y), len(w.w), len(w.h), float(w.button), float(w.active), w.value,
                                 px(w.origin_x), len(w.kind == W::Kind::Stick ? w.knob_y : w.origin_y), px(w.knob_x), controls.config().opacity};
            out.insert(out.end(), std::begin(row), std::end(row));
            labels += w.label + "\n";
        }
        const auto s = switcher();
        const float row[] = {float(W::Kind::Action), float(W::Shape::Rect), (s.x + origin) / scale, s.y / scale, s.w / scale,
                             s.h / scale, 0, 0, 0, 0, 0, 0, controls.config().opacity};
        out.insert(out.end(), std::begin(row), std::end(row));
        labels += controls.layout() == gt3r::TouchLayout::Driving ? "MENU\n" : "DRIVE\n";
        return out;
    }

private:
    void apply() {
        auto ini = gt3r::IniDocument::parse(settings);
        if (!ini.get("touch", "steering")) ini.set("touch", "steering", "drag");
        ini.set("touch", "look", "off");
        gt3r::TouchConfig config = gt3r::TouchConfig::load(ini);
        // Accelerator right, brake left where both thumbs are free. Steering with the left thumb: only if the player asks for it, "brake = left".
        if (!ini.get("touch", "brake")) config.apart = config.steering == gt3r::TouchConfig::Steering::Tilt;
        // The left thumb steers with a stick that stays in its place. "stick = off": the older way, dragging from wherever the thumb comes down.
        if (!ini.get("touch", "stick")) config.stick = true;
        controls.configure(config);
        // Only a button over the picture can cover an instrument.
        if (auto clear = ini.get("touch", "clear"); clear && *clear == "on" && !controls.strip()) {
            for (const Place &p : clear_places(game))
                if (!ini.get("touch", p.key) && !(config.apart && std::string_view(p.key) == "drive.handbrake")) config.set_placement(p.key, gt3r::TouchPlacement::parse(p.where));
            controls.configure(config);
        }
    }
    // Changes between the buttons for menus and those for driving. Top left, beside L1; while driving never over the picture if there is a strip.
    gt3r::TouchRect switcher() const {
        const float size = controls.config().size, left = std::max(14.0f, edge + 4);
        float x = 52 * size;
        if (controls.layout() == gt3r::TouchLayout::Driving && controls.strip()) x = std::clamp(origin - left - 52 * size, 0.0f, x);
        return {left - origin + x, std::max(14.0f, ceiling + 4), 48 * size, 20 * size};
    }
    void flip(bool on) {
        controls.set_layout(on ? gt3r::TouchLayout::Driving : gt3r::TouchLayout::Menu);
        paused = false;
    }
    const std::string game;
    std::string settings;
    std::mutex lock;
    gt3r::TouchControls controls;
    float scale = 1, origin = 0, roll = 0, edge = 0, ceiling = 0;
    bool steers = false, paused = false;
    std::chrono::steady_clock::time_point last{};
};

inline std::vector<gt3r::TouchBinding> bindings(std::string_view game) {
    using B = gt3r::PadButton;
    // Both TOCA games: gas, brake, handbrake, camera and look back were checked in a race. The checked profiles have automatic
    // gears, so R1 and L1 for the gears are still an assumption. L2, L3, R3 and Select did nothing to be seen.
    if (game == "RD2" || game == "RDH")
        return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
                {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
                {"drive.handbrake", B::Circle, "HB"}, {"drive.camera", B::Triangle, "CAM"},
                {"drive.look", B::R2, "REAR"}, {"drive.reverse", B::Triangle, "REV", true}};
    // WRC: Rally Evolved, from the game's own controls screen (DUALSHOCK 2, right handed). Select puts the car back on the road.
    if (game == "WRC")
        return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
                {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
                {"drive.handbrake", B::Circle, "HB"}, {"drive.camera", B::Triangle, "CAM"},
                {"drive.look", B::L2, "REAR"}, {"drive.reverse", B::Select, "RESET"}};
    return {};
}
inline std::vector<Place> clear_places(std::string_view game) {
    // TOCA 2: look back goes left of the pause button, off the race time; the handbrake goes up beside the brake, off the fuel gauge.
    if (game == "RD2") return {{"drive.look", "center -46 top 15"}, {"drive.handbrake", "right 162.7 bottom 130"}};
    // WRC: Rally Evolved the same, with the handbrake a little higher: the rev counter is taller.
    if (game == "WRC") return {{"drive.look", "center -46 top 15"}, {"drive.handbrake", "right 162.7 bottom 148"}};
    // Tokyo Xtreme Racer Zero and Rumble Racing: the high beam and the stunt button go up beside the brake, off the speedometer.
    if (game == "TXRZ") return {{"drive.handbrake", "right 162.7 bottom 165"}};
    if (game == "RUM") return {{"drive.handbrake", "right 162.7 bottom 130"}};
    // Wangan Midnight counts down the time in the middle of the top edge, between the two gauges: pause and camera go to the right corner.
    if (game == "WMN") return {{"drive.pause", "right 30 top 29"}, {"drive.camera", "right 76 top 29"}};
    return {};
}
}
