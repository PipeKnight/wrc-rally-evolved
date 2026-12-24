// What this port changed in GT3 Revisited's controls, and the host around them.
#include "test.hpp"
#include "host.hpp"
#include <cmath>

using namespace gt3r;
using Widget = TouchControls::Widget;

static TouchControls racing() {
    TouchConfig config;
    config.steering = TouchConfig::Steering::Drag, config.look = false;
    TouchControls t;
    t.configure(config);
    t.bind(mobile::bindings("RD2"));
    t.set_layout(TouchLayout::Driving);
    return t;
}
static const Widget &at(const TouchControls &t, std::string_view key) {
    for (const Widget &w : t.widgets()) if (key == w.key) return w;
    std::printf("no %s\n", std::string(key).c_str());
    ++failures();
    return t.widgets()[0];
}

TEST(pedal_tap_is_full_for_a_moment) {
    auto t = racing();
    const Widget gas = at(t, "drive.gas");
    t.finger_down(1, gas.x + 5, gas.y + gas.h - 2, 1);
    t.update(.02, 0);
    CHECK(t.pad().press(PadButton::Cross) < 120);
    t.finger_up(1);
    double held = 0;
    for (int i = 0; i < 20; ++i) {
        t.update(.02, 0);
        if (t.pad().press(PadButton::Cross) == 255) held += .02;
        else CHECK(!t.pad().down(PadButton::Cross));
    }
    CHECK(held > .13 && held < .18);
    // Held longer, it ends as it is released.
    t.finger_down(1, gas.x + 5, gas.y + gas.h - 2, 1);
    for (int i = 0; i < 12; ++i) t.update(.02, 0);
    t.finger_up(1);
    t.update(.02, 0);
    CHECK(!t.pad().down(PadButton::Cross));
}
TEST(steering_zero_follows_past_full_lock) {
    auto t = racing();
    const float range = .14f * 640;
    t.finger_down(1, 100, 250, 1);
    t.finger_move(1, 100 + 3 * range, 250, 1);
    t.update(.02, 0);
    CHECK(t.pad().axis(PadAxis::LX) == 255);
    t.finger_move(1, 100 + 2 * range, 250, 1);      // back by one range: straight ahead
    t.update(.02, 0);
    CHECK(std::abs(t.pad().axis(PadAxis::LX) - 128) <= 1);
    t.finger_move(1, 100 + range, 250, 1);
    t.update(.02, 0);
    CHECK(t.pad().axis(PadAxis::LX) == 0);
}
TEST(slipped_finger_keeps_pedal_and_wheel) {
    auto t = racing();
    const Widget gas = at(t, "drive.gas"), brake = at(t, "drive.brake");
    t.finger_down(1, gas.x + 5, gas.y + 5, 1);
    t.finger_move(1, gas.x + gas.w + 8, gas.y - 60 + 200, 1);
    t.update(.3, 0);
    CHECK(t.pad().down(PadButton::Cross));
    t.finger_down(2, 100, 250, 1);
    t.finger_move(2, brake.x + 5, brake.y + 50, 1);  // the steering finger crosses onto the brake
    t.update(.02, 0);
    CHECK(!t.pad().down(PadButton::Square) && t.pad().axis(PadAxis::LX) == 255);
}
TEST(release_clears_taps) {
    auto t = racing();
    const Widget gas = at(t, "drive.gas");
    t.finger_down(1, gas.x + 5, gas.y + 5, 1);
    t.update(.02, 0);
    t.finger_up(1);
    t.release_all();
    t.update(.02, 0);
    CHECK(t.pad().buttons == 0);
}
TEST(small_buttons_win_over_steering) {
    auto t = racing();
    for (const Widget &w : t.widgets()) {
        if (w.kind != Widget::Kind::Button || w.hidden) continue;
        t.release_all();
        t.finger_down(1, w.x, w.y, 1);
        t.update(.02, 0);
        CHECK(t.pad().down(w.button) && t.pad().axis(PadAxis::LX) == 128);
    }
}
TEST(host_places_and_reports_pixels) {
    // A 20:9 phone: 3200x1440, the camera's cutout on the left.
    mobile::Touch touch("RDH");
    touch.screen(3200, 1440, 130, 0, 0, 0);
    touch.driving(true);
    std::string labels;
    touch.poll();
    CHECK(touch.steering());
    auto rows = touch.widgets(labels);
    CHECK(!rows.empty() && rows.size() % 13 == 0);
    float gx = 0, gy = 0;
    for (size_t i = 0; i < rows.size(); i += 13) {
        const float *w = &rows[i];
        const bool round = w[1] == 1;
        CHECK((round ? w[2] - w[4] : w[2]) >= 0 && (round ? w[2] + w[4] : w[2] + w[4]) <= 3200.5f);
        CHECK((round ? w[3] - w[5] : w[3]) >= 0 && (round ? w[3] + w[5] : w[3] + w[5]) <= 1440.5f);
        if (int(w[0]) == int(Widget::Kind::Pedal) && int(w[6]) == int(PadButton::Cross)) gx = w[2] + 20, gy = w[3] + 20;
    }
    CHECK(gx > 2400);
    touch.event(mobile::Touch::Down, 0, gx, gy, 1);
    touch.event(mobile::Touch::Down, 1, 500, 900, 1);
    touch.event(mobile::Touch::Move, 1, 500 + .14f * 640 * 4, 900, 1);
    auto pad = touch.poll();
    CHECK(pad.press(PadButton::Cross) == 255 && pad.axis(PadAxis::LX) == 255);
    touch.event(mobile::Touch::Cancel, 0, 0, 0, 0);
    pad = touch.poll();
    CHECK(pad.buttons == 0 && pad.axis(PadAxis::LX) == 128);
    touch.event(mobile::Touch::OtherInput, 0, 0, 0, 0);
    touch.poll();
    CHECK(!touch.steering() && touch.widgets(labels).empty());
    touch.event(mobile::Touch::Down, 0, gx, gy, 1);
    touch.poll();
    CHECK(touch.steering());
    touch.configure("[touch]\nsteering = tilt\n");
    touch.tilt(.4f);
    CHECK(touch.poll().axis(PadAxis::LX) > 160);
}

TEST(pause_brings_the_menu_buttons) {
    mobile::Touch touch("RD2");
    touch.screen(3200, 1440, 130, 0, 0, 0);
    auto find = [&](std::string_view label, float &x, float &y) {
        std::string labels;
        auto rows = touch.widgets(labels);
        for (size_t i = 0, from = 0; i < rows.size(); i += 13) {
            const auto end = labels.find('\n', from);
            const bool round = rows[i + 1] == 1;
            if (labels.substr(from, end - from) == label) {
                x = rows[i + 2] + (round ? 0 : rows[i + 4] / 2), y = rows[i + 3] + (round ? 0 : rows[i + 5] / 2);
                return true;
            }
            from = end + 1;
        }
        return false;
    };
    auto tap = [&](float x, float y) {
        touch.event(mobile::Touch::Down, 0, x, y, 1);
        auto pad = touch.poll();
        touch.event(mobile::Touch::Up, 0, x, y, 1);
        touch.poll();
        return pad;
    };
    float x = 0, y = 0;
    touch.poll();
    CHECK(!touch.steering() && find("START", x, y) && !find("GAS", x, y) && find("DRIVE", x, y));
    CHECK(tap(x, y).buttons == 0 && touch.steering() && find("GAS", x, y));
    CHECK(find("||", x, y) && tap(x, y).down(PadButton::Start));
    CHECK(!touch.steering() && find("START", x, y));
    CHECK(tap(x, y).down(PadButton::Start) && !touch.steering());
    // Nothing of the menu lies under the switch.
    float sx = 0, sy = 0, lx = 0, ly = 0;
    CHECK(find("DRIVE", sx, sy) && find("L1", lx, ly) && sx - lx > 46 * 4);
}

int main() {
    for (auto &run : tests()) run();
    std::printf("%zu touch tests, %d failures\n", tests().size(), failures());
    return failures() != 0;
}
