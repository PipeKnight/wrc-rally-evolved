// Steer along a list of points from the car's own position in guest memory, for a race that no recorded tape fits.
// The controller of ../../pilot_rig.hpp. It reads only the guest, so every arm of a trial drives the same race.
#pragma once
#include "ps2/memory.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

namespace bench {
struct Row { unsigned mask = 0, lx = 128, ly = 128, gas = 0, brake = 0; };
struct Body { uint32_t at; float x, z, way = 0; unsigned hits = 0; };
struct Line { uint32_t at; unsigned points, stride; };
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
    // Look for the line in the game's memory: the longest run of points that lie `gap` metres apart. The address differs from track to track.
    bool find(unsigned stride, float gap) {
        constexpr uint32_t end = 0x02000000;
        const auto next = [&](uint32_t from) {
            if (from + stride + 12 > end) return false;
            float a[3], b[3];
            std::memcpy(a, ps2::g_ram + from, 12), std::memcpy(b, ps2::g_ram + from + stride, 12);
            const float x = a[0] - b[0], y = a[1] - b[1], z = a[2] - b[2];
            return std::fabs(std::sqrt(x * x + y * y + z * z) - gap) < gap * .01f;
        };
        uint32_t best = 0;
        unsigned most = 0;
        lines.clear();
        for (uint32_t at = 0x00100000; at < end; at += 16) {
            unsigned n = 1;
            while (next(at + (n - 1) * stride)) ++n;
            if (n > most) most = n, best = at;
            if (n >= 100) lines.push_back({at, n, stride});
            if (n > 50) at += (n - 1) * stride;
        }
        std::fprintf(stderr, "[drive] line at %08X, %u points\n", best, most);
        if (most < 100) return false;
        take(best, most, stride);
        return true;
    }
    // Look for the car as well, for a `player` that was not given: hold the throttle for three seconds and see which matrices moved the
    // way they point. The game keeps dozens of copies of the car's, so the distance that most of them agree on is the car's. The furthest
    // one is not: that was something else on four tracks of fifteen. The line is then the longest one under the car.
    Row seek() {
        const auto value = [](uint32_t at) { float v; std::memcpy(&v, ps2::g_ram + at, 4); return v; };
        if (!held++) {
            for (uint32_t at = 0x00100000; at + 64 <= 0x02000000; at += 16) {
                bool fits = true;
                for (int a = 0; a < 3 && fits; ++a)
                    for (int b = a; b < 3 && fits; ++b) {
                        float dot = 0;
                        for (int k = 0; k < 3; ++k) dot += value(at + 16 * a + 4 * k) * value(at + 16 * b + 4 * k);
                        fits = std::fabs(dot - (a == b)) < .01f;
                    }
                const float x = value(at + 48), z = value(at + 56);
                if (fits && std::isfinite(x + z)) bodies.push_back({at, x, z});
            }
            std::fprintf(stderr, "[drive] %zu matrices\n", bodies.size());
        }
        Row out;
        out.gas = 255;
        if (held < 150) return out;
        std::vector<float> ways;
        for (Body &b : bodies) {
            const float x = value(b.at + 48) - b.x, z = value(b.at + 56) - b.z, way = std::hypot(x, z);
            const float along = (x * value(b.at + 32) + z * value(b.at + 40)) / std::max(way, .001f);
            // Leave out buffers that hold something else now, and cameras.
            b.way = way > 3 && way < 80 && std::fabs(std::fabs(along) - 1) < .0015f ? std::copysign(way, along) : 0;
            if (b.way) ways.push_back(way);
        }
        std::sort(ways.begin(), ways.end());
        size_t most = 0;
        float car = 0;
        for (size_t i = 0, j = 0; i < ways.size(); ++i) {
            while (ways[i] - ways[j] > .05f) ++j;
            if (i - j + 1 > most) most = i - j + 1, car = ways[(i + j) / 2];
        }
        for (Body &b : bodies) b.hits += most > 2 && b.way && std::fabs(std::fabs(b.way) - car) < .05f;
        if (held < 175) return out;
        // Some copies lie in buffers that change places. Take one that agreed in every field.
        const Body *best = nullptr;
        for (const Body &b : bodies) if (b.hits && b.way && (!best || b.hits > best->hits)) best = &b;
        const Line *under = nullptr;
        for (const Line &l : lines) {
            if (!best || (under && l.points <= under->points)) continue;
            for (unsigned i = 0; i < l.points; ++i)
                if (std::hypot(value(l.at + i * l.stride) - value(best->at + 48), value(l.at + i * l.stride + 8) - value(best->at + 56)) < 15) { under = &l; break; }
        }
        std::fprintf(stderr, "[drive] %zu matrices moved %.2f m, car at %08X in %u of 26 fields, line at %08X\n", most, car, best ? best->at : 0, best ? best->hits : 0, under ? under->at : 0);
        if (under) address = best->at, ahead_is = best->way < 0 ? -1.f : 1.f, take(under->at, under->points, under->stride);
        else bodies.clear(), held = 0;
        return out;
    }
    // Hold `button` to be put back on the road after two seconds of standing or 12 m beside the line, then go slowly for a while.
    void help(unsigned button) { rescue = button; }
    unsigned rescues() const { return rescued; }
    bool lined() const { return road.size() > 2; }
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
    // Metres in a unit of the game, for a game that does not count in metres. Before race().
    void scale(float metres) {
        for (Point &p : road) p.x *= metres / unit, p.z *= metres / unit;
        unit = metres;
    }
    bool ready() const { return road.size() > 2 && address; }
    float moved() const { return metres; }
    Row operator()() {
        auto read = [&](int at) { float v; std::memcpy(&v, ps2::g_ram + address + at, 4); return v; };
        const float x = unit * read(48), z = unit * read(56), fx = ahead_is * read(32), fz = ahead_is * read(40);
        if (!std::isfinite(x + z + fx + fz) || std::hypot(fx, fz) < .75f) return {};
        if (!started) started = true, lastX = x, lastZ = z, lastFx = fx, lastFz = fz;
        float step = std::hypot(x - lastX, z - lastZ);
        if (step > 5) step = 0;         // put back on the road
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
        if (careful) goal = std::min(goal, 9.f);
        if (speed < goal - .35f) out.gas = 255;
        if (racing) {
            // Less throttle while it turns, and none in a slide: these cars spin.
            const float turn = std::abs(float(out.lx) - 128) / 126, spin = std::abs(angle);
            if (spin > 1.2f) out.gas = std::min(out.gas, speed < 6 ? 110u : 0u);
            else out.gas = unsigned(out.gas * std::clamp(1.25f - turn, .35f, 1.f));
        }
        if (speed > goal + 1.f) out.brake = 255;
        if (careful) --careful;
        if (rescue) {
            lost = !careful && (speed < 1.5f || best > 12 * 12) ? lost + 1 : 0;
            if (lost > 2 * rate) lost = 0, ++rescued, holding = unsigned(3 * rate), careful = unsigned(12 * rate);
            if (holding) --holding, out = {}, out.mask = rescue;
        } else if (racing) {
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
    float unit = 1;
    std::vector<Point> road;
    std::vector<Body> bodies;
    std::vector<Line> lines;
    unsigned held = 0;
    uint32_t address = 0;
    float top = 23, view = 90, slowing = 8, reach = 22;
    float rate = 50, speed = 0, yaw = 0, metres = 0, lastX = 0, lastZ = 0, lastFx = 0, lastFz = 0;
    unsigned still = 0, back = 0, rescue = 0, rescued = 0, lost = 0, holding = 0, careful = 0;
    bool started = false, racing = false, open = false;
    float ahead_is = 1, right_is = 1;
    size_t at = 0;
};
}
