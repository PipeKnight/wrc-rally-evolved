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
    bool ready() const { return road.size() > 2 && address; }
    float moved() const { return metres; }
    Row operator()() {
        auto read = [&](int at) { float v; std::memcpy(&v, ps2::g_ram + address + at, 4); return v; };
        const float x = read(48), z = read(56), fx = read(32), fz = read(40);
        if (!std::isfinite(x + z + fx + fz) || std::hypot(fx, fz) < .75f) return {};
        if (!started) started = true, lastX = x, lastZ = z, lastFx = fx, lastFz = fz;
        const float step = std::hypot(x - lastX, z - lastZ);
        metres += step;
        speed += .2f * (rate * step - speed);
        yaw += .22f * (rate * std::atan2(lastFz * fx - lastFx * fz, lastFx * fx + lastFz * fz) - yaw);
        lastX = x, lastZ = z, lastFx = fx, lastFz = fz;
        float best = 1e8f, px = x, pz = z;
        size_t next = 0;
        for (size_t i = 0; i < road.size(); ++i) {
            const Point &a = road[i], &b = road[(i + 1) % road.size()];
            const float dx = b.x - a.x, dz = b.z - a.z;
            const float t = std::clamp(((x - a.x) * dx + (z - a.z) * dz) / std::max(.001f, dx * dx + dz * dz), 0.f, 1.f);
            const float ax = a.x + t * dx, az = a.z + t * dz, d = (ax - x) * (ax - x) + (az - z) * (az - z);
            if (d < best) best = d, px = ax, pz = az, next = i + 1;
        }
        const float ahead = std::clamp(10.f + .46f * speed, 12.f, 22.f);
        float distance = 0, tx = px, tz = pz, goal = 23.f;
        for (size_t i = 0; i < road.size() && distance < 90; ++i) {
            const Point &b = road[(next + i) % road.size()];
            const float dx = b.x - px, dz = b.z - pz, length = std::hypot(dx, dz);
            if (distance < ahead && length > .001f) {
                const float t = std::min(1.f, (ahead - distance) / length);
                tx = px + t * dx, tz = pz + t * dz;
            }
            distance += length;
            goal = std::min(goal, std::sqrt(b.limit * b.limit + 8 * distance));
            px = b.x, pz = b.z;
        }
        const float angle = std::atan2(fz * (tx - x) - fx * (tz - z), fx * (tx - x) + fz * (tz - z));
        Row out;
        out.lx = unsigned(std::lround(128 + 126 * std::clamp(1.15f * angle - .25f * yaw, -.88f, .88f)));
        if (speed < goal - .35f) out.gas = 255;
        if (speed > goal + 1.f) out.brake = 255;
        return out;
    }

private:
    std::vector<Point> road;
    uint32_t address = 0;
    float rate = 50, speed = 0, yaw = 0, metres = 0, lastX = 0, lastZ = 0, lastFx = 0, lastFz = 0;
    bool started = false;
};
}
