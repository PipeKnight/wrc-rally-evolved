// Steer along a list of points from the car's own position in guest memory, for a race that no recorded tape fits.
// The controller of ../../pilot_rig.hpp. It reads only the guest, so every arm of a trial drives the same race.
#pragma once
#include "ps2/memory.hpp"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

namespace bench {
struct Row { unsigned mask = 0, lx = 128, ly = 128, gas = 0, brake = 0; };
struct Point { float x, z, limit; };        // limit: m/s

class Drive {
public:
    // `player`: the address of the car's matrix. Its third row is the direction, its fourth the position.
    void load(const std::string &file, uint32_t player, int hz) {
        std::ifstream in(file);
        for (Point p; in >> p.x >> p.z >> p.limit;) road.push_back(p);
        address = player;
        rate = float(hz);
    }
    // Or take the points from the game: `count` records of `stride` bytes that begin with x, y, z. They run from a start to a
    // finish, not in a circle.
    void take(uint32_t from, unsigned count, unsigned stride) {
        road.clear();
        for (unsigned i = 0; i < count; ++i) {
            float at[3];
            std::memcpy(at, ps2::g_ram + from + i * stride, sizeof at);
            road.push_back({at[0], at[2], 23});
        }
        open = true;
    }
    // `backwards`: the third row points out of the back of the car. `mirrored`: right is towards smaller X when the car looks along Z.
    void turn(bool backwards, bool mirrored) { ahead_is = backwards ? -1.f : 1.f, right_is = mirrored ? -1.f : 1.f; }
    unsigned point() const { return unsigned(at); }
    float pace() const { return speed; }
    // Race instead of cruising: speeds from the bends (`grip`: sideways m/s2), at most `most` m/s.
    void race(float grip, float most, float brakes) {
        const size_t n = road.size();
        if (n < 8 || grip <= 0) return;
        for (size_t i = 0; i < n; ++i) {
            // The circle through this point and its neighbours at least 12 m away.
            const auto away = [&](size_t step) {
                size_t j = i;
                do {
                    if (open && j == (step == 1 ? n - 1 : 0)) break;
                    j = (j + step) % n;
                } while (j != i && std::hypot(road[j].x - road[i].x, road[j].z - road[i].z) < 12);
                return j;
            };
            const Point &a = road[away(n - 1)], &b = road[i], &c = road[away(1)];
            const float ab = std::hypot(b.x - a.x, b.z - a.z), bc = std::hypot(c.x - b.x, c.z - b.z), ca = std::hypot(a.x - c.x, a.z - c.z);
            const float bend = 2 * std::abs((b.x - a.x) * (c.z - a.z) - (b.z - a.z) * (c.x - a.x)) / std::max(.001f, ab * bc * ca);
            road[i].limit = std::min(most, std::sqrt(grip / std::max(bend, 1e-5f)));
        }
        top = most, view = 220, slowing = 2 * brakes, reach = 40, racing = true;
    }
    bool ready() const { return road.size() > 2 && address; }
    float moved() const { return metres; }
    Row operator()() {
        auto read = [&](int at) { float v; std::memcpy(&v, ps2::g_ram + address + at, 4); return v; };
        const float x = read(48), z = read(56), fx = ahead_is * read(32), fz = ahead_is * read(40);
        if (!std::isfinite(x + z + fx + fz) || std::hypot(fx, fz) < .75f) return {};
        if (!started) started = true, lastX = x, lastZ = z, lastFx = fx, lastFz = fz;
        const float step = std::hypot(x - lastX, z - lastZ);
        metres += step;
        speed += .2f * (rate * step - speed);
        yaw += .22f * (rate * std::atan2(lastFz * fx - lastFx * fz, lastFx * fx + lastFz * fz) - yaw);
        lastX = x, lastZ = z, lastFx = fx, lastFz = fz;
        float best = 1e8f, px = x, pz = z;
        size_t next = 0;
        for (size_t i = 0; i + open < road.size(); ++i) {
            const Point &a = road[i], &b = road[(i + 1) % road.size()];
            const float dx = b.x - a.x, dz = b.z - a.z;
            const float t = std::clamp(((x - a.x) * dx + (z - a.z) * dz) / std::max(.001f, dx * dx + dz * dz), 0.f, 1.f);
            const float ax = a.x + t * dx, az = a.z + t * dz, d = (ax - x) * (ax - x) + (az - z) * (az - z);
            if (d < best) best = d, px = ax, pz = az, next = i + 1;
        }
        at = next;
        const float ahead = std::clamp(10.f + .46f * speed, 12.f, reach);
        float distance = 0, tx = px, tz = pz, goal = top;
        for (size_t i = 0; i < road.size() && distance < view; ++i) {
            if (open && next + i >= road.size()) break;
            const Point &b = road[(next + i) % road.size()];
            const float dx = b.x - px, dz = b.z - pz, length = std::hypot(dx, dz);
            if (distance < ahead && length > .001f) {
                const float t = std::min(1.f, (ahead - distance) / length);
                tx = px + t * dx, tz = pz + t * dz;
            }
            distance += length;
            goal = std::min(goal, std::sqrt(b.limit * b.limit + slowing * distance));
            px = b.x, pz = b.z;
        }
        const float angle = std::atan2(fz * (tx - x) - fx * (tz - z), fx * (tx - x) + fz * (tz - z));
        Row out;
        out.lx = unsigned(std::lround(128 + 126 * right_is * std::clamp(1.15f * angle - .25f * yaw, -.88f, .88f)));
        if (speed < goal - .35f) out.gas = 255;
        if (racing) {
            // Less throttle while it turns, and none in a slide: these cars spin.
            const float turn = std::abs(float(out.lx) - 128) / 126, spin = std::abs(angle);
            if (spin > 1.2f) out.gas = std::min(out.gas, speed < 6 ? 110u : 0u);
            else out.gas = unsigned(out.gas * std::clamp(1.25f - turn, .35f, 1.f));
        }
        if (speed > goal + 1.f) out.brake = 255;
        if (racing) {
            // Against a wall for two seconds: back off for three with the wheels the other way.
            still = speed < 1.5f && metres > 50 ? still + 1 : 0;
            if (still > 2 * rate && !back) back = unsigned(3 * rate);
            if (back) {
                --back, still = 0;
                out.gas = 0, out.brake = 255, out.lx = 256 - std::max(out.lx, 1u);
            }
        }
        return out;
    }

private:
    std::vector<Point> road;
    uint32_t address = 0;
    float top = 23, view = 90, slowing = 8, reach = 22;
    float rate = 50, speed = 0, yaw = 0, metres = 0, lastX = 0, lastZ = 0, lastFx = 0, lastFz = 0;
    unsigned still = 0, back = 0;
    bool started = false, racing = false, open = false;
    float ahead_is = 1, right_is = 1;
    size_t at = 0;
};
}
