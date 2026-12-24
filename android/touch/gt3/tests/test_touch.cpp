// From GT3 Revisited v0.9.7 (41e11aece21f), MIT, see ../LICENSE: the tests of its touch controls
// that need nothing but touch_controls.h and config.h.
#include "../../test.hpp"
#include "base/config.h"
#include "input/touch_controls.h"
#include <algorithm>
#include <cmath>

using namespace gt3r;

namespace {

using Widget = TouchControls::Widget;

const Widget* find_widget(const TouchControls& t, Widget::Kind kind, PadButton b = PadButton::Count) {
    for (const Widget& w : t.widgets())
        if (w.kind == kind && (b == PadButton::Count || w.button == b)) return &w;
    return nullptr;
}

TouchControls driving(TouchConfig cfg = {}) {
    TouchControls t;
    t.configure(cfg);
    t.set_layout(TouchLayout::Driving);
    return t;
}

} // namespace

float cx(const TouchRect& r) { return r.x + r.w / 2; }
float cy(const TouchRect& r) { return r.y + r.h / 2; }

TEST(touch_hidden_until_touched) {
    TouchControls t = driving();
    CHECK(!t.visible());
    t.update(0.016, 0);
    CHECK(!t.pad().connected);
    const Widget* gas = find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    CHECK(gas != nullptr);
    // The first touch both shows the controls and acts.
    CHECK(t.finger_down(1, gas->x + gas->w / 2, gas->y + gas->h / 2, 1.0f));
    CHECK(t.visible());
    t.update(0.016, 0);
    CHECK(t.pad().connected);
    CHECK(t.pad().down(PadButton::Cross));
    // Gamepad / keyboard input hides them and releases everything.
    t.note_other_input();
    CHECK(!t.visible());
    t.update(0.016, 0);
    CHECK(!t.pad().down(PadButton::Cross));
    CHECK(!t.pad().connected);
}

TEST(touch_fade_while_watching) {
    TouchControls t;
    t.configure({});
    t.set_layout(TouchLayout::Menu);
    t.note_touch();
    const Widget* start = find_widget(t, Widget::Kind::Button, PadButton::Start);
    CHECK(start != nullptr);
    const float sx = start->x + (start->shape == Widget::Shape::Rect ? start->w / 2 : 0);
    const float sy = start->y + (start->shape == Widget::Shape::Rect ? start->h / 2 : 0);
    t.set_fade(true);
    auto run = [&](double s) {
        for (double e = 0; e < s; e += 0.05) t.update(0.05, 0);
    };
    run(TouchControls::kFadeDelay - 0.2);
    CHECK(t.alpha() == 1.0f && !t.faded_out()); // shown for a while first
    run(0.2 + TouchControls::kFadeOut + 0.1);
    CHECK(t.alpha() == 0.0f && t.faded_out());
    CHECK(t.visible()); // (still laid out: the HUD keeps its place)
    // Faded out: a tap anywhere is the overlay's and presses nothing.
    CHECK(t.hit(320, 100));
    CHECK(t.finger_down(1, sx, sy, 1.0f));
    t.finger_up(1);
    t.update(0.05, 0);
    CHECK(!t.pad().down(PadButton::Start));
    CHECK(t.alpha() > 0.0f && !t.faded_out());
    run(TouchControls::kFadeIn);
    CHECK(t.alpha() == 1.0f);
    // Shown again: the controls work, and a held finger keeps them from fading.
    CHECK(!t.hit(320, 100));
    CHECK(t.finger_down(2, sx, sy, 1.0f));
    run(TouchControls::kFadeDelay + TouchControls::kFadeOut + 1);
    CHECK(t.pad().down(PadButton::Start));
    CHECK(t.alpha() == 1.0f);
    t.finger_up(2);
    run(TouchControls::kFadeDelay + TouchControls::kFadeOut + 0.1);
    CHECK(t.faded_out());
    // Leaving the replay (its pause menu, the race's results) shows them at once.
    t.set_fade(false);
    CHECK(t.alpha() == 1.0f && !t.faded_out());
}

TEST(touch_modes) {
    TouchConfig cfg;
    cfg.mode = TouchConfig::Mode::On;
    TouchControls on = driving(cfg);
    CHECK(on.visible());
    cfg.mode = TouchConfig::Mode::Off;
    TouchControls off = driving(cfg);
    off.note_touch();
    CHECK(!off.visible());
    CHECK(!off.finger_down(1, 600, 300, 1.0f));
    TouchControls none;
    none.note_touch();
    CHECK(!none.visible()); // TouchLayout::None
}

TEST(touch_pedal_pressure_from_position) {
    TouchControls t = driving();
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    t.finger_down(1, gas.x + gas.w / 2, gas.y + gas.h - 1, 1.0f); // bottom edge
    t.update(0.016, 0);
    u8 low = t.pad().press(PadButton::Cross);
    t.finger_move(1, gas.x + gas.w / 2, gas.y + 2, 1.0f); // top
    t.update(0.016, 0);
    u8 high = t.pad().press(PadButton::Cross);
    CHECK(low > 60 && low < 120); // pedal_min 0.35
    CHECK(high == 255);
    CHECK(t.pad().down(PadButton::Cross));

    TouchConfig full;
    full.pedals = TouchConfig::Pedals::Full;
    TouchControls f = driving(full);
    f.finger_down(1, gas.x + gas.w / 2, gas.y + gas.h - 1, 0.2f);
    f.update(0.016, 0);
    CHECK(f.pad().press(PadButton::Cross) == 255);

    TouchConfig area;
    area.pedals = TouchConfig::Pedals::Area;
    TouchControls a = driving(area);
    a.finger_down(1, gas.x + gas.w / 2, gas.y + 2, 0.6f);
    a.update(0.016, 0);
    CHECK(std::abs(int(a.pad().press(PadButton::Cross)) - 153) <= 1);
}

TEST(touch_slide_between_pedals) {
    TouchControls t = driving();
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    const Widget brake = *find_widget(t, Widget::Kind::Pedal, PadButton::Square);
    t.finger_down(7, brake.x + brake.w / 2, brake.y + brake.h / 2, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Square));
    CHECK(!t.pad().down(PadButton::Cross));
    t.finger_move(7, gas.x + gas.w / 2, gas.y + gas.h / 2, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Cross));
    CHECK(!t.pad().down(PadButton::Square));
    t.finger_up(7);
    t.update(0.016, 0);
    CHECK(t.pad().buttons == 0);
}

TEST(touch_ghost_and_line_buttons) {
    const auto by_key = [](const TouchControls& c, std::string_view key) -> const Widget* {
        for (const Widget& w : c.widgets())
            if (key == w.key) return &w;
        return nullptr;
    };
    for (float size : {0.6f, 1.0f, 1.3f, 1.6f})
        for (bool left_handed : {false, true})
            for (bool drag : {false, true})
                for (float side : {0.0f, 70.0f})
                    for (int extra : {-1, 0}) {
                        TouchConfig cfg;
                        cfg.size = size, cfg.left_handed = left_handed;
                        cfg.steering = drag ? TouchConfig::Steering::Drag : TouchConfig::Steering::Buttons;
                        TouchControls t = driving(cfg);
                        t.set_screen(-side, 0, 640 + side, 360);
                        t.set_extra_button(extra, "X");
                        t.note_touch();
                        CHECK(!by_key(t, "drive.ghost") && !by_key(t, "drive.line"));
                        const TouchRect area = t.safe_area();
                        t.set_switches({.ghost = true});
                        CHECK(by_key(t, "drive.ghost") && !by_key(t, "drive.line"));
                        const Widget alone = *by_key(t, "drive.ghost");
                        t.set_switches({.ghost = true, .line = true});
                        const TouchRect with = t.safe_area();
                        CHECK(with.x == area.x && with.y == area.y && with.w == area.w && with.h == area.h);
                        const Widget *g = by_key(t, "drive.ghost"), *l = by_key(t, "drive.line");
                        CHECK(g && l);
                        if (!g || !l) continue;
                        CHECK(l->x == g->x && l->y < g->y && (left_handed ? l->x > 480 : l->x < 160));
                        CHECK(alone.x == l->x && alone.y == l->y);
                        for (const Widget* b : {g, l}) {
                            const float hr = b->w * 1.2f;
                            CHECK(b->x - b->w >= -side && b->x + b->w <= 640 + side && b->y - b->w >= 0);
                            for (const Widget& w : t.widgets()) {
                                if (w.kind == Widget::Kind::Steering || &w == b) continue;
                                if (w.shape == Widget::Shape::Circle) CHECK(std::hypot(w.x - b->x, w.y - b->y) > hr + w.w * 1.2f);
                                else CHECK(b->y + hr <= w.y || b->y - hr >= w.y + w.h || b->x + hr <= w.x || b->x - hr >= w.x + w.w);
                            }
                        }
                    }

    // Pressed once a tap, and nothing on the pad. A finger sliding onto one presses nothing.
    TouchControls t = driving();
    t.set_switches({.ghost = true, .line = true});
    const Widget ghost = *by_key(t, "drive.ghost"), line = *by_key(t, "drive.line");
    CHECK(t.finger_down(1, ghost.x, ghost.y, 1.0f));
    t.finger_up(1);
    t.update(0.016, 0);
    CHECK(t.action_pressed(TouchAction::Ghost) && !t.action_pressed(TouchAction::Line) && t.pad().buttons == 0);
    t.update(0.016, 0);
    CHECK(!t.action_pressed(TouchAction::Ghost));
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    CHECK(t.finger_down(1, gas.x + 5, gas.y + 5, 1.0f));
    t.finger_move(1, ghost.x, ghost.y, 1.0f);
    t.update(0.016, 0);
    CHECK(!t.action_held(TouchAction::Ghost) && t.pad().down(PadButton::Cross));

    // Gray while what it switches is hidden, with the finger that switched it still on it.
    CHECK(!by_key(t, "drive.ghost")->off && !by_key(t, "drive.line")->off);
    CHECK(t.finger_down(3, ghost.x, ghost.y, 1.0f));
    t.update(0.016, 0);
    t.set_switches({.ghost = true, .line = true, .ghost_off = true});
    t.update(0.016, 0);
    CHECK(by_key(t, "drive.ghost")->off && !by_key(t, "drive.line")->off);
    CHECK(t.action_held(TouchAction::Ghost) && !t.action_pressed(TouchAction::Ghost)); // (not pressed again)
    t.finger_up(3);

    // Buttons that come and go leave the other fingers on theirs; one on the button that went holds nothing.
    t.set_extra_button(2, "X");
    CHECK(t.finger_down(2, line.x, line.y, 1.0f));
    t.set_switches({.line = true});
    t.set_extra_button(-1, "");
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Cross) && t.action_held(TouchAction::Line));
    t.set_switches({});
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Cross) && !t.action_held(TouchAction::Line));
}

TEST(touch_ghost_and_line_placement) {
    for (bool left_handed : {false, true}) {
        TouchConfig cfg;
        cfg.left_handed = left_handed;
        TouchControls t = driving(cfg);
        t.set_switches({.ghost = true, .line = true});
        const TouchRect line = t.group_bounds("drive.line");
        cfg.set_placement("drive.ghost", t.placement_at("drive.ghost", 250, 150));
        IniDocument ini;
        cfg.save(ini);
        t.configure(TouchConfig::load(ini));
        const TouchRect g = t.group_bounds("drive.ghost"), l = t.group_bounds("drive.line");
        CHECK(std::fabs(g.x + g.w / 2 - 250) <= 1 && std::fabs(g.y + g.h / 2 - 150) <= 1);
        CHECK(l.x == line.x && l.y == line.y);
    }
    const TouchConfig cfg = TouchConfig::load(IniDocument::parse("[touch]\ndrive.ghost = hidden\n"));
    CHECK(cfg.hidden("drive.ghost") && !cfg.hidden("drive.line"));
}

TEST(touch_drag_steering_and_multitouch) {
    TouchConfig cfg;
    cfg.steering = TouchConfig::Steering::Drag;
    TouchControls t = driving(cfg);
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    const float range = cfg.steer_range * 640.0f;
    CHECK(t.finger_down(1, 120, 260, 1.0f)); // steering zone (left half)
    CHECK(t.finger_down(2, gas.x + 5, gas.y + 5, 1.0f));
    t.update(0.016, 0);
    CHECK(t.pad().axis(PadAxis::LX) == 128); // origin = centre
    t.finger_move(1, 120 + range * 0.5f, 250, 1.0f);
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_f(PadAxis::LX) - 0.5f) < 0.02f);
    CHECK(t.pad().down(PadButton::Cross)); // other finger still on the gas
    t.finger_move(1, 120 - range * 3, 250, 1.0f); // past full lock
    t.update(0.016, 0);
    CHECK(t.pad().axis(PadAxis::LX) == 0);
    // The steering finger never turns into a button press.
    t.finger_move(1, gas.x + 5, gas.y + 5, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().axis(PadAxis::LX) == 255);
    t.finger_up(1);
    t.update(0.016, 0);
    CHECK(t.pad().axis(PadAxis::LX) == 128);
}

TEST(touch_look_around) {
    constexpr float kRange = TouchControls::kLookRange;
    TouchConfig drag;
    drag.steering = TouchConfig::Steering::Drag;
    TouchControls t = driving(drag);
    // Between the steering zone and the pedals: open screen.
    CHECK(t.opens_look(400, 200));
    CHECK(t.finger_down(1, 400, 200, 1.0f));
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::RX)) < 0.01f && t.pad().axis_fine(PadAxis::RY) < -0.99f); // ahead
    t.finger_move(1, 400 + kRange, 230, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().axis_fine(PadAxis::RX) > 0.99f && std::fabs(t.pad().axis_fine(PadAxis::RY)) < 0.01f); // right
    t.finger_move(1, 400 - kRange * 2.5f, 200, 1.0f); // past behind: behind
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::RX)) < 0.01f && t.pad().axis_fine(PadAxis::RY) > 0.99f);
    // It presses nothing, even dragged over the gas; a second finger drives as usual.
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    t.finger_move(1, gas.x + 5, gas.y + 5, 1.0f);
    CHECK(t.finger_down(2, 120, 260, 1.0f)); // the steering zone: steers
    t.finger_move(2, 160, 260, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().buttons == 0 && t.pad().axis_f(PadAxis::LX) > 0.2f);
    t.finger_up(1);
    t.update(0.016, 0);
    CHECK(t.pad().axis(PadAxis::RX) == 128 && t.pad().axis(PadAxis::RY) == 128); // let go
    // Near a control (the brake's side, the steering zone's edge): nothing.
    const Widget brake = *find_widget(t, Widget::Kind::Pedal, PadButton::Square);
    CHECK(!t.opens_look(brake.x - TouchControls::kLookClear / 2, brake.y + brake.h / 2));
    CHECK(!t.finger_down(3, brake.x - TouchControls::kLookClear / 2, brake.y + brake.h / 2, 1.0f));
    CHECK(!t.opens_look(330, 200) && !t.opens_look(120, 260));
    // Tilt steering: the zone is open screen.
    TouchConfig tilt;
    tilt.steering = TouchConfig::Steering::Tilt;
    TouchControls tt = driving(tilt);
    CHECK(tt.opens_look(120, 260));
    CHECK(tt.finger_down(1, 120, 260, 1.0f));
    tt.finger_move(1, 120 - kRange, 260, 1.0f);
    tt.update(0.016, 0);
    CHECK(tt.pad().axis_fine(PadAxis::RX) < -0.99f); // left
    // Off, and the menus.
    TouchConfig off;
    off.look = false;
    TouchControls to = driving(off);
    CHECK(!to.opens_look(400, 200) && !to.finger_down(1, 400, 200, 1.0f));
    TouchControls menu;
    menu.set_layout(TouchLayout::Menu);
    CHECK(!menu.opens_look(320, 180));
}

TEST(touch_tilt_steering) {
    TouchConfig cfg;
    cfg.steering = TouchConfig::Steering::Tilt;
    cfg.mode = TouchConfig::Mode::On;
    TouchControls t = driving(cfg);
    t.update(0.016, 0.02f); // ~1 degree of roll: inside the deadzone
    CHECK(t.pad().axis(PadAxis::LX) == 128);
    t.update(0.016, -1.0f); // past the 45-degree range: full lock
    CHECK(t.pad().axis(PadAxis::LX) == 0);
    t.update(0.016, 0.52f * 0.785398f); // 0.52 of the range: half lock
    CHECK(std::fabs(t.pad().axis_f(PadAxis::LX) - 0.5f) < 0.02f);
    // A finger in the (unused) steering zone does nothing in tilt mode.
    t.finger_down(1, 100, 300, 1.0f);
    t.update(0.016, 0.0f);
    CHECK(t.pad().axis(PadAxis::LX) == 128);

    // The range is adjustable: 22.5 degrees reaches full lock at half the roll.
    TouchConfig narrow = cfg;
    narrow.tilt_range = 22.5f;
    TouchControls n = driving(narrow);
    n.update(0.016, 0.3f); // ~17 degrees of the 22.5-degree range
    CHECK(n.pad().axis_f(PadAxis::LX) > 0.7f);
    n.update(0.016, 0.4f); // ~23 degrees: full lock
    CHECK(n.pad().axis(PadAxis::LX) == 255);
    // Wider: 90 degrees needs twice the roll.
    TouchConfig wide = cfg;
    wide.tilt_range = 90.0f;
    TouchControls w = driving(wide);
    w.update(0.016, 0.785398f); // 45 degrees: half of the range
    CHECK(std::fabs(w.pad().axis_f(PadAxis::LX) - 0.5f) < 0.05f);
}

TEST(touch_layout_switch_releases) {
    TouchControls t = driving();
    const Widget* start = find_widget(t, Widget::Kind::Button, PadButton::Start);
    CHECK(start != nullptr);
    t.finger_down(3, start->x, start->y, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Start));
    t.set_layout(TouchLayout::Menu); // pause menu opened
    t.update(0.016, 0);
    CHECK(!t.pad().down(PadButton::Start));
    t.finger_up(3); // the late "up" is harmless
}

TEST(touch_menu_dpad_and_face_buttons) {
    TouchControls t;
    t.set_layout(TouchLayout::Menu);
    const Widget pad = *find_widget(t, Widget::Kind::DPad);
    const float cx = pad.x + pad.w / 2, cy = pad.y + pad.h / 2;
    CHECK(t.finger_down(1, cx, cy - pad.h * 0.4f, 1.0f));
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Up));
    t.finger_move(1, cx + pad.w * 0.4f, cy + 2, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Right));
    CHECK(!t.pad().down(PadButton::Up));
    t.finger_move(1, cx, cy, 1.0f); // centre: dead zone
    t.update(0.016, 0);
    CHECK(t.pad().buttons == 0);
    t.finger_up(1);

    const Widget cross = *find_widget(t, Widget::Kind::Button, PadButton::Cross);
    CHECK(t.hit(cross.x, cross.y));
    CHECK(t.finger_down(2, cross.x, cross.y, 1.0f));
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Cross));
    CHECK(t.pad().press(PadButton::Cross) == 255);
    // Taps away from the controls go to the screen underneath.
    CHECK(!t.hit(320, 180));
    CHECK(!t.finger_down(3, 320, 180, 1.0f));
}

TEST(touch_left_handed_mirrors) {
    TouchConfig cfg;
    cfg.steering = TouchConfig::Steering::Drag;
    cfg.left_handed = true;
    TouchControls t = driving(cfg);
    const Widget* gas = find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    const Widget* steer = find_widget(t, Widget::Kind::Steering);
    CHECK(gas->x < 200);
    CHECK(steer->x >= 319);
}

TEST(touch_config_roundtrip) {
    IniDocument ini = IniDocument::parse(
        "[touch]\nmode = on\nsteering = tilt\npedals = area\npedal_min = 0.2\nsteer_range = 9\ntilt_range = 30\n"
        "opacity = 0.8\nsize = 1.2\nleft_handed = on\nlook = off\n");
    TouchConfig c = TouchConfig::load(ini);
    CHECK(!c.look && TouchConfig::load(IniDocument{}).look);
    CHECK(c.mode == TouchConfig::Mode::On);
    CHECK(c.steering == TouchConfig::Steering::Tilt);
    CHECK(c.pedals == TouchConfig::Pedals::Area);
    CHECK(std::fabs(c.pedal_min - 0.2f) < 1e-6f);
    CHECK(c.steer_range == 0.5f); // clamped
    CHECK(std::fabs(c.tilt_range - 30.0f) < 1e-6f);
    CHECK(c.left_handed);
    IniDocument out;
    c.save(out);
    TouchConfig d = TouchConfig::load(out);
    CHECK(d.mode == c.mode && d.steering == c.steering && d.pedals == c.pedals && d.left_handed && !d.look);
    CHECK(std::fabs(d.size - 1.2f) < 1e-3f && std::fabs(d.opacity - 0.8f) < 1e-3f);
    CHECK(std::fabs(d.tilt_range - 30.0f) < 1e-3f && std::fabs(TouchConfig{}.tilt_range - 45.0f) < 1e-6f);
    TouchConfig def = TouchConfig::load(IniDocument{});
    CHECK(def.mode == TouchConfig::Mode::Auto && def.steering == TouchConfig::Steering::Buttons);
}

TEST(touch_tap_shorter_than_a_frame) {
    TouchControls t;
    t.set_layout(TouchLayout::Menu);
    const Widget cross = *find_widget(t, Widget::Kind::Button, PadButton::Cross);
    t.finger_down(1, cross.x, cross.y, 1.0f);
    t.finger_up(1); // down and up between two frames
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Cross)); // reported once...
    t.update(0.016, 0);
    CHECK(!t.pad().down(PadButton::Cross)); // ...then released
}

TEST(touch_controls_use_side_bars) {
    // 20:9 phone: the 16:9 game area leaves ~80 UI units on each side.
    TouchConfig drag;
    drag.steering = TouchConfig::Steering::Drag;
    TouchControls t = driving(drag);
    t.set_screen(-80, 0, 720, 360);
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    CHECK(gas.x + gas.w > 690); // anchored to the right edge of the screen
    const Widget steer = *find_widget(t, Widget::Kind::Steering);
    CHECK(steer.x == -80.0f);
    CHECK(t.finger_down(1, -60, 300, 1.0f)); // a touch in the left bar steers
    t.finger_move(1, -60 + 0.14f * 640 * 0.5f, 300, 1.0f);
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_f(PadAxis::LX) - 0.5f) < 0.02f);
    // A smaller "screen" than the game area is ignored.
    t.set_screen(10, 10, 600, 300);
    CHECK(find_widget(t, Widget::Kind::Pedal, PadButton::Cross)->x + gas.w <= 640.0f);
}

TEST(touch_controls_avoid_cutout_insets) {
    // Phone with a display cutout on the left (27 UI units) and small
    // rounded-corner insets elsewhere.
    TouchControls t;
    t.set_layout(TouchLayout::Menu);
    t.set_screen(-70, 0, 710, 360);
    const float pad_x = find_widget(t, Widget::Kind::DPad)->x;
    t.set_insets(27, 11, 11, 11);
    CHECK(find_widget(t, Widget::Kind::DPad)->x >= -70 + 27 + 4 - 0.01f); // clear of the cutout
    CHECK(find_widget(t, Widget::Kind::DPad)->x > pad_x);
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::L1)->x >= -70 + 31 - 0.01f);
    // Left-handed: the pedals move to the cutout side and keep clear of it.
    TouchConfig lh;
    lh.left_handed = true;
    TouchControls d = driving(lh);
    d.set_screen(-70, 0, 710, 360);
    d.set_insets(27, 11, 11, 11);
    const Widget gas = *find_widget(d, Widget::Kind::Pedal, PadButton::Cross);
    CHECK(gas.x >= -70 + 31 - 0.01f && gas.x < 0);
    // Right-handed: the pedals keep their normal margin from the right edge.
    TouchControls r = driving();
    r.set_screen(-70, 0, 710, 360);
    const float gx = find_widget(r, Widget::Kind::Pedal, PadButton::Cross)->x;
    r.set_insets(27, 11, 11, 11);
    CHECK(std::fabs(find_widget(r, Widget::Kind::Pedal, PadButton::Cross)->x - (gx - 1)) < 0.01f); // 11 + 4 vs 14
}

TEST(touch_safe_area) {
    TouchConfig drag; // the drag zone
    drag.steering = TouchConfig::Steering::Drag;
    TouchControls t = driving(drag);
    TouchRect hidden = t.safe_area();
    CHECK(hidden.x == 0 && hidden.y == 0 && hidden.w == 640 && hidden.h == 360);
    t.note_touch();
    TouchRect a = t.safe_area();
    const Widget brake = *find_widget(t, Widget::Kind::Pedal, PadButton::Square);
    CHECK(a.x == 0);                      // the steering zone doesn't count
    CHECK(a.x + a.w < brake.x);           // right edge clear of the pedal cluster (incl. handbrake)
    CHECK(a.y > 30 && a.y < 60);          // below the pause/camera row
    CHECK(a.y + a.h == 360);
    // With wide side bars most of the cluster leaves the game area.
    t.set_screen(-80, 0, 720, 360);
    TouchRect wide = t.safe_area();
    CHECK(wide.x + wide.w > a.x + a.w + 60);
    // Menu layout: D-pad on the left, face buttons on the right.
    t.set_layout(TouchLayout::Menu);
    t.set_screen(0, 0, 640, 360);
    TouchRect m = t.safe_area();
    CHECK(m.x > 100 && m.x + m.w < 540);
}

TEST(touch_game_area_sizes) {
    // Settings -> Display -> Aspect ratio: the game area 800 wide (fill on a 20:9 phone) or
    // 480 (4:3, with the window's bars beside it).
    TouchControls t = driving();
    t.set_game_area(800, 360);
    TouchRect hidden = t.safe_area();
    CHECK(hidden.x == 0 && hidden.w == 800 && hidden.h == 360);
    CHECK(t.screen().w == 800); // the screen is never smaller than the game area
    t.note_touch();
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    CHECK(gas.x + gas.w > 760); // at the game area's right edge
    TouchRect a = t.safe_area();
    CHECK(a.x + a.w <= find_widget(t, Widget::Kind::Pedal, PadButton::Square)->x);
    CHECK(a.x + a.w > 400 && a.y + a.h == 360);
    // 4:3 on a 20:9 phone: the window reaches 160 units past each side; the controls sit there.
    t.set_game_area(480, 360);
    t.set_screen(-160, 0, 640, 360);
    TouchRect c = t.safe_area();
    CHECK(c.x >= 0 && c.x + c.w <= 480);
    CHECK(c.w > 400); // the pedals are mostly in the right-hand bar
}

TEST(touch_control_bounds) {
    TouchConfig drag; // the drag zone
    drag.steering = TouchConfig::Steering::Drag;
    TouchControls t = driving(drag);
    CHECK(t.control_bounds().empty()); // hidden
    t.note_touch();
    const std::vector<TouchRect> b = t.control_bounds();
    // All but the steering zone and the song buttons (hidden without custom music).
    CHECK(b.size() + 3 == t.widgets().size());
    const Widget gas = *find_widget(t, Widget::Kind::Pedal, PadButton::Cross);
    const Widget up = *find_widget(t, Widget::Kind::Button, PadButton::R2);
    bool gas_seen = false, up_seen = false;
    for (const TouchRect& r : b) {
        gas_seen |= r.x == gas.x && r.y == gas.y && r.w == gas.w && r.h == gas.h;
        up_seen |= r.x == up.x - up.w && r.y == up.y - up.w && r.w == 2 * up.w && r.h == 2 * up.w; // circle's box
    }
    CHECK(gas_seen && up_seen);
    // The race HUD's corner blocks keep their places beside the driving layout at its normal
    // size (16:9 and 20:9): the top corners hold no control down to the shift buttons but reverse,
    // which comes up under the lap list's last line (112.5..120.5: left to cover it), and on 20:9
    // stays in the side bar.
    for (float x1 : {640.0f, 710.0f}) {
        t.set_screen(640 - x1, 0, x1, 360);
        const Widget rev = *find_widget(t, Widget::Kind::Button, PadButton::Triangle);
        for (const TouchRect& r : t.control_bounds()) {
            const bool top_left = r.x < 200 && r.y < 150, top_right = r.x + r.w > 500 && r.y < 150;
            if (r.x == rev.x - rev.w && r.y == rev.y - rev.w) CHECK(r.y > 120.5f - 24 && (x1 == 640 || r.x >= 640));
            else CHECK(!top_left && !top_right);
        }
    }
}

TEST(touch_clear_above_moves_buttons_off_controls) {
    // The title menu's "GT3R menu" button, bottom of the left bar, on a 20:9 phone.
    const TouchRect button{6, 314, 68, 22};
    for (bool left_handed : {false, true}) {
        TouchConfig cfg;
        cfg.left_handed = left_handed; // face buttons in that corner instead of the D-pad
        for (float size : {0.6f, 1.0f, 1.6f}) {
            cfg.size = size;
            TouchControls t;
            t.configure(cfg);
            t.set_layout(TouchLayout::Menu);
            t.set_screen(-70, 0, 710, 360);
            TouchRect hidden = t.clear_above(button);
            CHECK(hidden.x == button.x && hidden.y == button.y); // hidden controls: left alone
            t.note_touch();
            TouchRect r = t.clear_above(button);
            CHECK(r.x == button.x && r.w == button.w && r.h == button.h);
            CHECK(r.y < button.y && r.y > 50); // above the corner cluster, below L1
            // Nowhere on it is a touch taken by the controls.
            for (float x = r.x; x <= r.x + r.w; x += 2)
                for (float y = r.y; y <= r.y + r.h; y += 2) CHECK(!t.hit(x, y));
        }
    }
    // Already clear: unchanged.
    TouchControls t;
    t.set_layout(TouchLayout::Menu);
    t.note_touch();
    TouchRect mid = t.clear_above({300, 150, 40, 20});
    CHECK(mid.x == 300 && mid.y == 150);
}

TEST(touch_gt3_race_buttons) {
    // The driving layout presses the race pad's buttons in GT3's meaning.
    TouchControls t = driving();
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::R2)->label == "UP");
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::L2)->label == "DOWN");
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::R1)->label == "CAM");
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::Select) == nullptr); // no respawn, as in GT3
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::Triangle)->label == "REV"); // GT3's reverse ("back")
}

TEST(touch_placement_parse_and_format) {
    TouchPlacement p = TouchPlacement::parse("right 40 bottom 66 size 1.2");
    CHECK(p.ax == TouchPlacement::AnchorX::Right && p.ay == TouchPlacement::AnchorY::Bottom);
    CHECK(p.x == 40 && p.y == 66 && std::fabs(p.scale - 1.2f) < 1e-6f && !p.hidden);
    CHECK(TouchPlacement::parse(p.to_string()) == p);
    TouchPlacement q = TouchPlacement::parse("Centre -12.5, Top 20, hidden");
    CHECK(q.ax == TouchPlacement::AnchorX::Centre && q.x == -12.5f && q.ay == TouchPlacement::AnchorY::Top && q.hidden);
    CHECK(q.to_string() == "center -12.5 top 20 hidden");
    // Half a position, junk, out-of-range sizes.
    TouchPlacement h = TouchPlacement::parse("left 30 size 9 banana");
    CHECK(!h.moved() && h.scale == TouchPlacement::kMaxScale);
    CHECK(TouchPlacement::parse("").is_default());
    CHECK(TouchPlacement::parse("hidden").to_string() == "hidden");
}

TEST(touch_placement_config_roundtrip) {
    IniDocument ini = IniDocument::parse("[touch]\nsize = 1.0\ndrive.gas = left 30 bottom 40\ndrive.camera = hidden\n"
                                         "menu.buttons = size 1.5\nmenu.unknown = left 1 top 1\ndrive.brake = \n");
    TouchConfig c = TouchConfig::load(ini);
    CHECK(c.placements.size() == 3); // unknown keys and default placements are dropped
    CHECK(c.placement("drive.gas").ax == TouchPlacement::AnchorX::Left);
    CHECK(c.placement("drive.camera").hidden);
    CHECK(c.customized(TouchLayout::Driving) && c.customized(TouchLayout::Menu));
    c.set_placement("drive.camera", TouchPlacement{}); // back to default: dropped
    c.reset_placements(TouchLayout::Menu);
    CHECK(!c.customized(TouchLayout::Menu) && c.placements.size() == 1);
    c.save(ini);
    CHECK(ini.get("touch", "drive.gas") == std::optional<std::string>("left 30 bottom 40"));
    CHECK(!ini.get("touch", "drive.camera") && !ini.get("touch", "menu.buttons") && !ini.get("touch", "drive.brake"));
    CHECK(ini.get("touch", "menu.unknown")); // not ours: left alone
    TouchConfig d = TouchConfig::load(ini);
    CHECK(d.placements == c.placements);
}

TEST(touch_placement_moves_and_resizes) {
    TouchConfig cfg;
    TouchControls def = driving(cfg);
    const TouchRect gas0 = def.group_bounds("drive.gas");
    // The gas pedal 60 units in from the left edge, 80 up from the bottom, half again as big.
    cfg.set_placement("drive.gas", TouchPlacement::parse("left 60 bottom 120 size 1.5"));
    TouchControls t = driving(cfg);
    const TouchRect gas = t.group_bounds("drive.gas");
    CHECK(std::fabs(gas.w - gas0.w * 1.5f) < 0.01f && std::fabs(gas.h - gas0.h * 1.5f) < 0.01f);
    CHECK(std::fabs(cx(gas) - (14 + 60)) < 0.01f && std::fabs(cy(gas) - (346 - 120)) < 0.01f);
    // Everything else stays where the layout puts it.
    CHECK(t.group_bounds("drive.brake").x == def.group_bounds("drive.brake").x);
    // It still drives, over the steering zone (controls take touches first).
    t.note_touch();
    CHECK(t.finger_down(1, cx(gas), cy(gas), 1.0f));
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Cross));
    CHECK(t.pad().axis_f(PadAxis::LX) == 0.0f);
    // Too big to fit where it was put: pushed back onto the screen (a moved control may
    // reach past the margin, right up to the edges).
    cfg.set_placement("drive.gas", TouchPlacement::parse("left 0 bottom 0 size 2"));
    TouchControls big = driving(cfg);
    const TouchRect g2 = big.group_bounds("drive.gas");
    CHECK(std::fabs(g2.x) < 0.01f && std::fabs(g2.y + g2.h - 360) < 0.01f);
}

TEST(touch_placement_follows_screen_edges) {
    // A control placed 50 units in from the right edge and 30 from the top keeps those
    // distances on screens of other shapes (16:9, 20:9 phone, 4:3 tablet).
    TouchConfig cfg;
    cfg.set_placement("drive.camera", TouchPlacement::parse("right 50 top 30"));
    for (TouchRect s : {TouchRect{0, 0, 640, 360}, TouchRect{-80, 0, 800, 360}, TouchRect{0, -60, 640, 480}}) {
        TouchControls t = driving(cfg);
        t.set_screen(s.x, s.y, s.x + s.w, s.y + s.h);
        const TouchRect b = t.group_bounds("drive.camera");
        CHECK(std::fabs(cx(b) - (s.x + s.w - 14 - 50)) < 0.01f);
        CHECK(std::fabs(cy(b) - (s.y + 14 + 30)) < 0.01f);
    }
}

TEST(touch_placement_at_roundtrip) {
    // What the editor does: drop a control at a point, save, rebuild; it is there.
    for (bool left_handed : {false, true}) {
        TouchConfig cfg;
        cfg.left_handed = left_handed;
        TouchControls t = driving(cfg);
        t.set_screen(-70, 0, 710, 360);
        t.set_insets(27, 11, 11, 11);
        for (auto [x, y] : {std::pair{100.0f, 200.0f}, std::pair{330.0f, 60.0f}, std::pair{600.0f, 300.0f}}) {
            TouchPlacement p = t.placement_at("drive.handbrake", x, y);
            CHECK(p.moved());
            cfg.set_placement("drive.handbrake", p);
            t.configure(cfg);
            const TouchRect b = t.group_bounds("drive.handbrake");
            CHECK(std::fabs(cx(b) - x) <= 0.5f && std::fabs(cy(b) - y) <= 0.5f);
        }
        // Off the screen: kept on it, right up to its corner (past the margin and the cutout).
        cfg.set_placement("drive.handbrake", t.placement_at("drive.handbrake", -200, 500));
        t.configure(cfg);
        const TouchRect b = t.group_bounds("drive.handbrake");
        CHECK(std::fabs(b.x + 70) <= 0.5f && std::fabs(b.y + b.h - 360) <= 0.5f);
    }
}

TEST(touch_placement_reaches_cutout_edge) {
    // Issue 468: a phone with a punch-hole camera on the left. The default layout keeps
    // clear of the cutout's whole strip, but the player can drag the steering buttons (or
    // any control) into it, up to the screen's edge, and the layout keeps them there.
    TouchConfig cfg;
    cfg.steering = TouchConfig::Steering::Buttons;
    TouchControls t = driving(cfg);
    t.set_screen(-70, 0, 710, 360);
    t.set_insets(27, 11, 11, 11);
    const TouchRect def = t.group_bounds("drive.steer");
    CHECK(def.x >= -70 + 31 - 0.01f); // default: clear of the cutout
    const TouchPlacement p = t.placement_at("drive.steer", -70 + def.w / 2, 360 - def.h / 2);
    CHECK(p.ax == TouchPlacement::AnchorX::Left && p.x < def.w / 2); // centre nearer the edge than the area
    cfg.set_placement("drive.steer", TouchPlacement::parse(p.to_string()));
    t.configure(cfg);
    const TouchRect b = t.group_bounds("drive.steer");
    CHECK(std::fabs(b.x + 70) <= 0.5f && std::fabs(b.y + b.h - 360) <= 0.5f);
    // The moved buttons still steer.
    t.note_touch();
    CHECK(t.finger_down(1, b.x + 2, b.y + b.h - 2, 1.0f));
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::Left));
}

TEST(touch_placement_groups_and_hidden) {
    // The face buttons move and resize as one; hidden controls draw nothing and take no touches.
    TouchConfig cfg;
    TouchControls def;
    def.configure(cfg);
    def.set_layout(TouchLayout::Menu);
    const TouchRect g0 = def.group_bounds("menu.buttons");
    cfg.set_placement("menu.buttons", TouchPlacement::parse("left 60 top 60 size 0.8"));
    cfg.set_placement("menu.select", TouchPlacement::parse("hidden"));
    TouchControls t;
    t.configure(cfg);
    t.set_layout(TouchLayout::Menu);
    t.note_touch();
    const TouchRect g = t.group_bounds("menu.buttons");
    CHECK(std::fabs(g.w - g0.w * 0.8f) < 0.01f);
    CHECK(std::fabs(cx(g) - (14 + 60)) < 0.01f && std::fabs(cy(g) - (14 + 60)) < 0.01f);
    const Widget cross = *find_widget(t, Widget::Kind::Button, PadButton::Cross);
    const Widget tri = *find_widget(t, Widget::Kind::Button, PadButton::Triangle);
    CHECK(cross.y > tri.y && std::fabs(cross.x - tri.x) < 0.01f); // still a diamond
    const Widget sel = *find_widget(t, Widget::Kind::Button, PadButton::Select);
    CHECK(sel.hidden && !t.hit(sel.x + sel.w / 2, sel.y + sel.h / 2));
    CHECK(t.key_at(sel.x + sel.w / 2, sel.y + sel.h / 2) == "menu.select"); // the editor still finds it
    CHECK(t.control_bounds().size() + 1 == t.widgets().size());            // all but the hidden one
    CHECK(!t.finger_down(1, sel.x + sel.w / 2, sel.y + sel.h / 2, 1.0f));
    CHECK(t.key_at(320, 200).empty());
}

TEST(touch_photo_layout) {
    TouchControls t;
    t.set_layout(TouchLayout::Photo);
    CHECK(!find_widget(t, Widget::Kind::DPad));
    const Widget stick = *find_widget(t, Widget::Kind::Stick);
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::L2) && find_widget(t, Widget::Kind::Button, PadButton::R2));
    CHECK(find_widget(t, Widget::Kind::Button, PadButton::Cross) && find_widget(t, Widget::Kind::Button, PadButton::Circle));
    // The stick: as far as the knob is pushed, out to the rim (up = the stick's up).
    CHECK(t.finger_down(1, stick.x, stick.y, 1.0f));
    t.finger_move(1, stick.x + stick.w * 0.5f, stick.y, 1.0f);
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::LX) - 0.5f) < 0.02f);
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::LY)) < 0.02f);
    t.finger_move(1, stick.x, stick.y - stick.w * 3, 1.0f); // past the rim, and sliding off it
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::LY) + 1.0f) < 0.02f);
    CHECK(t.widgets()[0].active);
    t.finger_up(1);
    t.update(0.016, 0);
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::LY)) < 0.02f);
    // DOWN holds L2.
    const Widget down = *find_widget(t, Widget::Kind::Button, PadButton::L2);
    t.finger_down(2, down.x, down.y, 1.0f);
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::L2) && !t.pad().down(PadButton::R2));
    t.finger_up(2);
    t.update(0.016, 0);
    // One finger on the open screen drags, and takes the touch (nothing reaches the screen).
    const float cx = 320, cy = 150;
    CHECK(t.finger_down(3, cx, cy, 1.0f));
    CHECK(t.hit(cx, cy));
    t.finger_move(3, cx + 30, cy - 10, 1.0f);
    t.update(0.016, 0);
    TouchGesture g = t.take_gesture();
    CHECK(std::fabs(g.drag_x - 30) < 1e-3f && std::fabs(g.drag_y + 10) < 1e-3f && g.pinch == 1);
    CHECK(!t.take_gesture().any()); // (taken)
    CHECK(std::fabs(t.pad().axis_fine(PadAxis::LX)) < 0.02f); // (no stick)
    // A second finger: the pair pinches instead (spread to twice the distance).
    CHECK(t.finger_down(4, cx + 30 + 40, cy - 10, 1.0f));
    t.update(0.016, 0);
    t.finger_move(4, cx + 30 + 80, cy - 10, 1.0f);
    g = t.take_gesture();
    CHECK(std::fabs(g.pinch - 2.0f) < 1e-3f && g.drag_x == 0);
    t.finger_up(4);
    t.update(0.016, 0);
    t.finger_move(3, cx + 40, cy - 10, 1.0f); // one again: a drag
    g = t.take_gesture();
    CHECK(std::fabs(g.drag_x - 10) < 1e-3f && g.pinch == 1);
}

TEST(touch_photo_menu_focus_roll) {
    TouchControls t;
    t.set_game_area(640, 360);
    t.set_layout(TouchLayout::Photo);
    auto action = [&](TouchAction a) -> const Widget* {
        for (const Widget& w : t.widgets())
            if (w.kind == Widget::Kind::Action && w.action == a) return &w;
        return nullptr;
    };
    const Widget* focus = action(TouchAction::Focus);
    CHECK(focus && std::fabs(focus->x - 320) < 1e-3f && std::fabs(focus->y - 180) < 1e-3f);
    t.finger_down(1, 320, 180, 1.0f);
    t.update(0.016, 0);
    CHECK(t.action_pressed(TouchAction::Focus));
    CHECK(!t.take_gesture().any()); // (a tap on the crosshair is no aim)
    t.finger_up(1);
    t.update(0.016, 0);
    const Widget roll = *action(TouchAction::RollLeft);
    t.finger_down(2, roll.x, roll.y, 1.0f);
    t.update(0.016, 0);
    t.update(0.016, 0);
    CHECK(t.action_held(TouchAction::RollLeft) && !t.action_pressed(TouchAction::RollLeft)); // (held: pressed once)
    t.finger_up(2);
    t.update(0.016, 0);
    CHECK(!action(TouchAction::FollowNext)); // the menu hidden
    t.set_photo_menu(true, {"Roadside", "1/60 s", "f/5.6", "16:9", "Landscape", "Off"});
    const Widget* next = action(TouchAction::ShutterNext);
    CHECK(next && action(TouchAction::FollowPrev) && action(TouchAction::ShutterPrev));
    CHECK(action(TouchAction::AspectNext) && action(TouchAction::GridPrev) && action(TouchAction::ApertureNext) &&
          action(TouchAction::OrientationPrev));
    t.finger_down(3, next->x + next->w / 2, next->y + next->h / 2, 1.0f);
    t.update(0.016, 0);
    CHECK(t.action_pressed(TouchAction::ShutterNext));
    t.set_photo_menu(true, {"Roadside", "1/30 s", "f/5.6", "16:9", "Landscape", "Off"}); // (a new value, the finger still on it)
    t.update(0.016, 0);
    CHECK(t.action_held(TouchAction::ShutterNext) && !t.action_pressed(TouchAction::ShutterNext));
    t.set_photo_menu(false, {"Roadside", "1/30 s", "f/5.6", "16:9", "Landscape", "Off"}); // hidden under the finger: it lets go
    t.update(0.016, 0);
    CHECK(!t.action_held(TouchAction::ShutterNext));
    CHECK(!action(TouchAction::ShutterNext));
}

TEST(touch_driving_top_row_apart) {
    TouchControls t;
    t.set_layout(TouchLayout::Driving);
    const auto by_key = [&](std::string_view key) -> const Widget* {
        for (const Widget& w : t.widgets())
            if (key == w.key) return &w;
        return nullptr;
    };
    const Widget* pause = by_key("drive.pause");
    const Widget* cam = by_key("drive.camera");
    CHECK(pause && cam);
    if (!pause || !cam) return;
    // Their touch areas (1.2 x the radius) are apart: a tap at the camera's near edge changes the view
    // and never pauses.
    CHECK(cam->x - cam->w * 1.2f > pause->x + pause->w * 1.2f);
    const float edge = cam->x - cam->w * 1.2f + 0.5f;
    CHECK(t.finger_down(1, edge, cam->y, 1.0f));
    t.update(0.016, 0);
    CHECK(t.pad().down(PadButton::R1) && !t.pad().down(PadButton::Start));
    t.finger_up(1);
    t.update(0.016, 0);
    // A tap that misses the camera by a third of its radius (a finger's width off) still doesn't pause.
    const float miss = cam->x - cam->w * 1.2f - cam->w / 3;
    t.finger_down(2, miss, cam->y, 1.0f);
    t.update(0.016, 0);
    CHECK(!t.pad().down(PadButton::Start) && !t.pad().down(PadButton::R1));
    t.finger_up(2);
    t.update(0.016, 0);
}
