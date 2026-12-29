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

// "Toggle Case : L2 button" on WRC's name screen: every shoulder button is there, alone under the finger.
TEST(menu_has_every_shoulder_button) {
    const std::pair<const char *, PadButton> all[] = {{"menu.l1", PadButton::L1}, {"menu.l2", PadButton::L2},
                                                      {"menu.r1", PadButton::R1}, {"menu.r2", PadButton::R2}};
    for (const char *game : {"WRC", "RD2", "RDH"}) {
        auto t = racing();
        t.bind(mobile::bindings(game));
        t.set_layout(TouchLayout::Menu);
        for (const auto &[key, wanted] : all) {
            const Widget w = at(t, key);
            CHECK(!w.hidden && w.button == wanted);
            t.finger_down(1, w.x + w.w / 2, w.y + w.h / 2, 1);
            t.update(.02, 0);
            for (const auto &[other, button] : all) CHECK(t.pad().down(button) == (button == wanted));
            t.finger_up(1);
            t.update(.02, 0);
            CHECK(!t.pad().down(wanted));
        }
        const Widget pad = at(t, "menu.dpad"), low = at(t, "menu.l2");
        CHECK(low.y + low.h < pad.y);
    }
}

// The rally game's own controls screen: Circle is the handbrake, L2 looks back, Select puts the car back on the road.
TEST(rally_buttons) {
    auto t = racing();
    t.bind(mobile::bindings("WRC"));
    t.set_layout(TouchLayout::Driving);
    const Widget gas = at(t, "drive.gas"), brake = at(t, "drive.brake"), hand = at(t, "drive.handbrake"), look = at(t, "drive.look"),
                 reset = at(t, "drive.reverse");
    CHECK(gas.button == PadButton::Cross && brake.button == PadButton::Square && hand.button == PadButton::Circle);
    CHECK(look.button == PadButton::L2 && reset.button == PadButton::Select && !reset.hidden && reset.label == "RESET");
    // Steering, part of the brake and the handbrake together, as for a hairpin. The brake reaches the game as pressure.
    t.finger_down(1, 100, 250, 1);
    t.finger_move(1, 100 + .07f * 640, 250, 1);
    t.finger_down(2, brake.x + brake.w / 2, brake.y + brake.h * .6f, 1);
    t.finger_down(3, hand.x + hand.w / 2, hand.y + hand.h / 2, 1);
    for (int i = 0; i < 12; ++i) t.update(.02, 0);
    const auto pad = t.pad();
    CHECK(pad.axis(PadAxis::LX) > 140 && pad.axis(PadAxis::LX) < 250);
    CHECK(pad.press(PadButton::Square) > 40 && pad.press(PadButton::Square) < 250);
    CHECK(pad.down(PadButton::Circle) && !pad.down(PadButton::Cross));
    t.finger_up(3);
    t.update(.02, 0);
    CHECK(!t.pad().down(PadButton::Circle) && t.pad().down(PadButton::Square));
}

int main() {
    for (auto &run : tests()) run();
    std::printf("%zu touch tests, %d failures\n", tests().size(), failures());
    return failures() != 0;
}
// The accelerator on the right, the brake on the left (the owner's wish of 29 December 2026), in each way to steer.
static TouchControls apart(TouchConfig::Steering steering, std::string_view game = "RD2") {
    TouchConfig config;
    config.steering = steering, config.look = false, config.apart = true;
    TouchControls t;
    t.configure(config);
    t.set_game_area(480, 360);
    t.set_screen(-160, 0, 640, 360);            // 20:9 with a 4:3 picture
    t.bind(mobile::bindings(game));
    t.set_layout(TouchLayout::Driving);
    return t;
}
// Nothing lies on the picture as long as there are strips beside it, no two controls share a place, and the pedals stay large.
TEST(brake_left_and_accelerator_right) {
    using S = TouchConfig::Steering;
    for (float side : {160.0f, 150.0f, 120.0f, 80.0f, 0.0f}) for (S steering : {S::Tilt, S::Drag, S::Buttons}) for (const char *game : {"RD2", "RDH", "WRC"}) {
        auto t = apart(steering, game);
        t.set_screen(-side, 0, 480 + side, 360);
        CHECK((t.strip() > 0) == (side > 0));
        const Widget gas = at(t, "drive.gas"), brake = at(t, "drive.brake"), up = at(t, "drive.up"), down = at(t, "drive.down"), hand = at(t, "drive.handbrake");
        CHECK(gas.x + gas.w / 2 > 400 && brake.x + brake.w / 2 < 85 && gas.w >= 60 && gas.h >= 130 && brake.w >= 60 && brake.h >= 55);
        CHECK((hand.x < 240) == (steering == S::Tilt));                                      // only where the left thumb is free
        CHECK(side > 0 ? up.y == down.y && down.x < up.x && up.y + up.w < gas.y : up.x == down.x && up.y < down.y);
        for (const Widget &a : t.widgets()) {
            if (a.hidden || a.kind == Widget::Kind::Steering) continue;
            const auto box = [](const Widget &w) { return w.shape == Widget::Shape::Circle ? TouchRect{w.x - w.w, w.y - w.w, 2 * w.w, 2 * w.w} : TouchRect{w.x, w.y, w.w, w.h}; };
            const auto p = box(a);
            CHECK(p.x >= -side && p.x + p.w <= 480 + side && p.y >= 0 && p.y + p.h <= 360);
            if (side > 0) CHECK(p.x + p.w <= 0 || p.x >= 480);
            for (const Widget &b : t.widgets()) {
                if (&a >= &b || b.hidden || b.kind == Widget::Kind::Steering) continue;
                const auto q = box(b);
                CHECK(p.x + p.w <= q.x + .01f || q.x + q.w <= p.x + .01f || p.y + p.h <= q.y + .01f || q.y + q.h <= p.y + .01f);
            }
        }
    }
}
TEST(brake_goes_left_with_tilt_only) {
    const auto brake = [](const char *text) {
        mobile::Touch t("RD2");
        t.configure(text);
        t.screen(2400, 1080, 0, 0, 0, 0);
        t.driving(true);
        std::string labels;
        const auto v = t.widgets(labels);
        for (size_t i = 0; i + 13 <= v.size(); i += 13)
            if (int(v[i]) == int(Widget::Kind::Pedal) && int(v[i + 6]) == int(PadButton::Square)) return v[i + 2];
        return -1.0f;
    };
    CHECK(brake("[touch]\nsteering = tilt\nclear = on\n") < 200 && brake("[touch]\nsteering = drag\nclear = on\n") > 1900);
    CHECK(brake("[touch]\nsteering = buttons\n") > 1900 && brake("[touch]\nsteering = drag\nbrake = left\n") < 200);
    CHECK(brake("[touch]\nbrake = right\nsteering = tilt\n") > 1900);
    CHECK(brake("[touch]\ndrive.brake = right 300 bottom 90\nsteering = tilt\n") > 1000);       // a line of the player's own file
}
// The same for what the view draws, the host's MENU included, on the owner's phone and with a camera cutout.
TEST(the_picture_stays_free) {
    for (const char *steering : {"tilt", "drag", "buttons"}) for (const char *game : {"RD2", "RDH", "WRC", "WMN"}) for (float cutout : {0.0f, 100.0f}) {
        mobile::Touch t(game, mobile::bindings(mobile::bindings(game).empty() ? "WRC" : game));
        t.configure(std::string("[touch]\nsteering = ") + steering + "\nbrake = left\nclear = on\n");
        t.screen(2400, 1080, cutout, 0, 0, 0);
        t.driving(true);
        std::string labels;
        const auto v = t.widgets(labels);
        for (size_t i = 0; i + 13 <= v.size(); i += 13) {
            if (int(v[i]) == int(Widget::Kind::Steering)) continue;
            const float l = v[i + 1] == 1 ? v[i + 2] - v[i + 4] : v[i + 2], r = v[i + 2] + v[i + 4];
            CHECK(l >= cutout && r <= 2400 && (r <= 480 || l >= 1920));
        }
    }
}
TEST(one_thumb_steers_and_brakes) {
    auto t = apart(TouchConfig::Steering::Drag);
    const Widget brake = at(t, "drive.brake"), hand = at(t, "drive.handbrake");
    const float range = .14f * 640;
    t.finger_down(1, brake.x + brake.w / 2, brake.y + 10, 1);                       // straight onto the brake: full, straight ahead
    t.update(.02, 0);
    CHECK(t.pad().press(PadButton::Square) == 255 && t.pad().axis(PadAxis::LX) == 128);
    t.finger_move(1, brake.x + brake.w / 2 + .3f * range, brake.y + 10, 1);
    t.update(.3, 0);
    CHECK(t.pad().press(PadButton::Square) == 255 && t.pad().axis(PadAxis::LX) > 150);
    t.finger_move(1, brake.x + brake.w / 2 + range, brake.y + 10, 1);                // off the brake: it steers on
    t.update(.02, 0);
    CHECK(!t.pad().down(PadButton::Square) && t.pad().axis(PadAxis::LX) == 255);
    t.finger_up(1);
    t.update(.02, 0);
    CHECK(!t.pad().down(PadButton::Square) && t.pad().axis(PadAxis::LX) == 128);
    t.finger_down(1, brake.x + brake.w + 20, brake.y - 20, 1);                       // steering first, then down onto the brake
    t.update(.3, 0);
    CHECK(!t.pad().down(PadButton::Square));
    t.finger_move(1, brake.x + brake.w - 5, brake.y + 40, 1);
    t.update(.02, 0);
    CHECK(t.pad().down(PadButton::Square) && t.pad().axis(PadAxis::LX) < 128);
    t.finger_move(1, hand.x, hand.y, 1);                                             // nothing else is pressed by the way
    t.update(.02, 0);
    CHECK(!t.pad().down(PadButton::Circle) && !t.pad().down(PadButton::Square));
}
TEST(shared_edge_of_brake_and_arrows) {
    auto t = apart(TouchConfig::Steering::Buttons);
    const Widget brake = at(t, "drive.brake"), left = at(t, "drive.steer");
    CHECK(left.button == PadButton::Left && left.y == brake.y + brake.h);
    const auto press = [&](float x, float y) { t.release_all(); t.finger_down(1, x, y, 1); t.update(.02, 0); return t.pad(); };
    auto pad = press(left.x + 20, left.y + 60);
    CHECK(pad.down(PadButton::Left) && !pad.down(PadButton::Square));
    pad = press(left.x + 20, left.y + 8);
    CHECK(pad.down(PadButton::Left) && pad.press(PadButton::Square) == 255);
    pad = press(left.x + left.w + 30, brake.y + brake.h - 8);
    CHECK(pad.down(PadButton::Right) && !pad.down(PadButton::Left) && pad.press(PadButton::Square) == 255);
    pad = press(left.x + 20, brake.y + 10);
    CHECK(!pad.down(PadButton::Left) && pad.down(PadButton::Square));
}
TEST(tilt_leaves_the_thumbs_to_the_pedals) {
    auto t = apart(TouchConfig::Steering::Tilt);
    const Widget brake = at(t, "drive.brake"), hand = at(t, "drive.handbrake"), gas = at(t, "drive.gas");
    t.finger_down(1, brake.x + 5, brake.y + 5, 1);
    t.finger_down(2, gas.x + 5, gas.y + 5, 1);
    t.finger_down(3, hand.x, hand.y, 1);
    t.update(.3, .4f);
    CHECK(t.pad().press(PadButton::Square) == 255 && t.pad().press(PadButton::Cross) == 255 && t.pad().down(PadButton::Circle));
    CHECK(t.pad().axis(PadAxis::LX) > 160);
}

// The stick of the drag steering: whole in the empty strip at the left, the pedals side by side in the right one, nothing on the picture and
// nothing over anything else. On the phone's own shapes: 20:9 with the camera hole at either end, 19.5:9 and 18:9.
TEST(stick_stands_in_the_strip) {
    struct Phone { float w, h, left, right; };
    for (const Phone p : {Phone{2400, 1080, 0, 0}, Phone{2400, 1080, 105, 0}, Phone{2400, 1080, 0, 105}, Phone{3200, 1440, 140, 0}, Phone{2340, 1080, 80, 0}, Phone{2160, 1080, 0, 0}}) {
        mobile::Touch t("RD2");
        t.configure("[touch]\nsteering = stick\nclear = on\n");
        t.screen(p.w, p.h, p.left, 0, p.right, 0);
        t.driving(true);
        t.poll();
        std::string labels;
        const auto v = t.widgets(labels);
        const float unit = p.h / 360, from = (p.w - p.h * 4 / 3) / 2, to = p.w - from;
        struct Box { float l, t, r, b; bool round; };
        std::vector<Box> all;
        int sticks = 0, pedals = 0;
        for (size_t i = 0; i + 13 <= v.size(); i += 13) {
            const float *a = &v[i];
            const Box b = a[1] == 1 ? Box{a[2] - a[4], a[3] - a[4], a[2] + a[4], a[3] + a[4], true} : Box{a[2], a[3], a[2] + a[4], a[3] + a[5], false};
            CHECK(b.l >= 0 && b.t >= 0 && b.r <= p.w && b.b <= p.h);
            CHECK(b.r <= from || b.l >= to);                                     // the picture is free
            for (const Box &o : all) {
                const float dx = std::max({o.l - b.r, b.l - o.r, 0.0f}), dy = std::max({o.t - b.b, b.t - o.b, 0.0f});
                const float apart = o.round && b.round ? std::hypot((o.l + o.r - b.l - b.r) / 2, (o.t + o.b - b.t - b.b) / 2) - (o.r - o.l + b.r - b.l) / 2 : std::max(dx, dy);
                CHECK(apart > 2 * unit);
            }
            all.push_back(b);
            if (int(a[0]) == int(Widget::Kind::Stick)) { ++sticks; CHECK(b.r <= from && b.r - b.l >= 100 * unit && b.t > p.h / 2 + 12 * unit); }
            if (int(a[0]) == int(Widget::Kind::Pedal)) { ++pedals; CHECK(b.l >= to && b.r - b.l >= 44 * unit && b.t > p.h / 2); }
        }
        CHECK(sticks == 1 && pedals == 2);
    }
}
TEST(stick_steers) {
    mobile::Touch t("RD2");
    t.configure("[touch]\nsteering = drag\n");
    t.screen(2400, 1080, 105, 0, 0, 0);
    t.driving(true);
    std::string labels;
    const auto stick = [&] {
        t.poll();
        labels.clear();
        const auto v = t.widgets(labels);
        for (size_t i = 0; i + 13 <= v.size(); i += 13) if (int(v[i]) == int(Widget::Kind::Stick)) return std::vector<float>(&v[i], &v[i] + 13);
        return std::vector<float>(13);
    };
    const auto at = stick();
    const float x = at[2], y = at[3], r = at[4];
    const auto lx = [&] { return t.poll().axes[size_t(PadAxis::LX)]; };
    const auto rest = lx();
    CHECK(at[11] == x && at[10] == y);
    t.event(mobile::Touch::Down, 1, x + r * .04f, y, 1);
    CHECK(lx() == rest);                                                         // not quite the middle
    t.event(mobile::Touch::Move, 1, x + r / 2, y - r * .8f, 1);
    const auto half = lx();
    CHECK(half > rest);
    t.event(mobile::Touch::Move, 1, x + r / 2, y, 1);
    CHECK(lx() == half);                                                         // the height does not count
    t.event(mobile::Touch::Move, 1, x + 6 * r, y, 1);                            // far over the picture: full lock, the knob stays on the plate
    const auto full = lx();
    CHECK(full > half);
    const auto out = stick();
    CHECK(out[7] == 1 && std::fabs(out[11] - (x + r)) < 1);
    t.event(mobile::Touch::Move, 1, x - r, y, 1);
    CHECK(lx() < rest);
    t.event(mobile::Touch::Up, 1, x - r, y, 1);
    CHECK(lx() == rest && stick()[11] == x);
    t.event(mobile::Touch::Down, 2, x + r * 1.05f, y - r * 1.2f, 1);             // beside the plate
    CHECK(lx() == full);
    t.event(mobile::Touch::Up, 2, x, y, 1);
    // Stick and both pedals at the same time, and no steering in the menus.
    t.event(mobile::Touch::Down, 3, x + r, y, 1);
    t.event(mobile::Touch::Down, 4, 2250, 900, 1);
    CHECK(lx() == full && t.poll().down(PadButton::Cross));
    t.event(mobile::Touch::Cancel, 0, 0, 0, 0);
    CHECK(lx() == rest && !t.poll().down(PadButton::Cross));
}
// Too little room beside the picture: the stick lies over it, as large as a thumb needs.
TEST(stick_without_strips) {
    mobile::Touch t("RD2");
    t.configure("[touch]\nclear = on\n");
    t.screen(1920, 1080, 0, 0, 0, 0);
    t.driving(true);
    std::string labels;
    const auto v = t.widgets(labels);
    int sticks = 0;
    for (size_t i = 0; i + 13 <= v.size(); i += 13)
        if (int(v[i]) == int(Widget::Kind::Stick)) { ++sticks; CHECK(v[i + 4] == 180 && v[i + 2] - v[i + 4] >= 0 && v[i + 3] + v[i + 4] <= 1080); }
    CHECK(sticks == 1);
}
// The race at 2400 x 1080, in pixels: what TOCA 2 and WRC: Rally Evolved draw there, and the controls around it.
TEST(clear_places_keep_the_instruments_free) {
    struct Box { float l, t, r, b; };
    const std::vector<Box> toca{{1470, 45, 1865, 260}, {540, 45, 760, 180}, {1550, 725, 1865, 1035}};
    const std::vector<Box> rally{{1490, 34, 1880, 150}, {525, 34, 795, 112}, {1526, 703, 1920, 1080}};     // time, stage, rev counter
    const std::vector<Box> zero{{1560, 650, 1880, 985}}, rumble{{1568, 752, 1872, 1000}};                // speedometer
    const std::vector<Box> wangan{{1116, 48, 1284, 172}, {528, 56, 1864, 104}, {1740, 140, 1880, 250}};  // time, gauges, the rival
    const auto run = [&](std::string_view game, bool clear) {
        // The games of ../games bring their own buttons; here only the places count. Wangan Midnight has no look back.
        auto buttons = mobile::bindings(mobile::bindings(game).empty() ? "WRC" : game);
        if (game == "WMN") std::erase_if(buttons, [](auto &b) { return b.key == std::string_view("drive.look"); }), buttons.push_back({"drive.look", PadButton::L2, "", true});
        mobile::Touch t(game, buttons);
        t.configure(clear ? "[touch]\nsteering = drag\nstick = off\nclear = on\n" : "[touch]\nsteering = drag\nstick = off\n");
        t.screen(2400, 1080, 0, 0, 0, 0);
        t.driving(true);
        std::string labels;
        return std::pair(t.widgets(labels), labels);
    };
    const auto covered = [&](const std::vector<float> &v, const std::vector<Box> &drawn) {
        int n = 0;
        for (size_t i = 0; i + 13 <= v.size(); i += 13) {
            if (v[i + 1] != 1) continue;                                         // the round ones
            const float x = v[i + 2], y = v[i + 3], r = v[i + 4];
            for (const Box &b : drawn)
                n += std::hypot(x - std::clamp(x, b.l, b.r), y - std::clamp(y, b.t, b.b)) < r;
        }
        return n;
    };
    const auto before = run("RD2", false), after = run("RD2", true);
    CHECK(covered(before.first, toca) == 2);
    CHECK(covered(after.first, toca) == 0);
    CHECK(covered(run("WRC", false).first, rally) == 2);
    CHECK(covered(run("WRC", true).first, rally) == 0);
    const std::pair<const char *, const std::vector<Box> *> shared[] = {{"TXRZ", &zero}, {"RUM", &rumble}, {"WMN", &wangan}};
    for (auto &[game, drawn] : shared) {
        CHECK(covered(run(game, false).first, *drawn) > 0);
        CHECK(covered(run(game, true).first, *drawn) == 0);
    }
    for (const char *game : {"RD2", "WRC", "TXRZ", "RUM", "WMN"}) {
        const auto before = run(game, false), after = run(game, true);
        CHECK(before.second == after.second && before.first.size() == after.first.size());
        int moved = 0;
        for (size_t i = 0; i + 13 <= after.first.size(); i += 13) {
            moved += !std::equal(&after.first[i], &after.first[i] + 13, &before.first[i]);
            for (size_t j = 0; j < i; j += 13) {                                 // no round button on another
                const float *a = &after.first[i], *b = &after.first[j];
                if (a[1] == 1 && b[1] == 1) CHECK(std::hypot(a[2] - b[2], a[3] - b[3]) > a[4] + b[4] + 12);
            }
        }
        CHECK(moved == (game == std::string_view("TXRZ") || game == std::string_view("RUM") ? 1 : 2));
    }
    CHECK(run("RDH", true).first == run("RDH", false).first);                    // TOCA 3 stays as it is
}
