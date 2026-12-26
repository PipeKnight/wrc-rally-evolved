// Leave out the vector programs of a picture that nobody will see. frame_drop.hpp stops such a picture at the graphics chip, after the
// vector unit has worked out all of its geometry. Here the vector thread decides itself, where the next picture begins in its own stream,
// and tells the drawing thread with a message, so that both leave out the same picture. Everything here runs on the vector thread.
// Data and registers still reach the vector unit and the GS; only the programs do not run. That is right for a game whose programs keep
// nothing from one picture to the next. Check the pictures and the guest's memory before turning it on for another game.
//
// A game may draw a screen only once, such as the background of a loading screen, and that may be the very picture left out. So only
// pictures with much geometry are left out, and their stream is kept until the next one ends. When either of them turns out to be small, the
// screen has changed: what was left out is drawn after all, before the finished picture is copied to the screen. For that VIF1 and VU1 go
// back to where they stood when that picture began. A picture often begins in the data of a command that came one message earlier, so its
// stream starts with the last message that found VIF1 and the packets complete.
#pragma once
#include "frame_drop.hpp"
#include "ps2/system.hpp"
#include "queue.hpp"
#include <bitset>
#include <cstring>
#include <vector>

namespace ps2::gs { unsigned pictures_waiting(); }                                      // gs.cpp
namespace ps2::gif { void transfer(int path, const std::uint8_t *data, std::uint32_t qwc); void vif1_idle(); }
namespace ps2::vif {
void transfer_words(int unit, const std::uint32_t *words, std::uint32_t count);
void write(int unit, std::uint32_t reg, std::uint32_t value);
// These four are added to vif.cpp by prepare.py.
bool at_rest();                                     // no command waits for the rest of itself
void note_registers();                              // before a message
void keep(int slot);                                // the registers noted last, and the memories, registers and code of VU1
bool restore(int slot);                             // false when VIF1 is in the middle of a command
}

namespace picture_skip {
using ps2::gs::queue::Type;
constexpr unsigned kBig = 200, kBigRow = 16;        // programs that make a big picture, and big pictures before one may be left out
constexpr unsigned kLongest = 6;                    // fields: a film may end the pictures without a last copy
constexpr std::size_t kMost = 16u << 20;            // bytes kept per picture
constexpr std::size_t kLead = 4096;                 // bytes of a message that may come before the beginning

// Follows the packets of one path far enough to see writes to FRAME.
struct Path {
    std::uint64_t regs = 0;
    std::uint32_t nloop = 0, nreg = 0, loop = 0, reg = 0, flg = 0;
    bool active = false, address_data = false;

    template <class Found> void follow(const std::uint8_t *data, std::uint32_t qwc, Found &&found) {
        for (std::uint32_t i = 0; i < qwc;) {
            const std::uint8_t *at = data + std::size_t(i) * 16;
            std::uint64_t d[2];
            std::memcpy(d, at, 16);
            if (!active) {
                *this = Path{d[1], std::uint32_t(d[0]) & 0x7FFFu, std::uint32_t(d[0] >> 60) & 15u, 0, 0, std::uint32_t(d[0] >> 58) & 3u};
                if (!nreg) nreg = 16;
                if (flg == 0) for (unsigned r = 0; r < nreg; ++r) address_data |= ((regs >> (r * 4)) & 15u) == 14u;
                active = nloop != 0;
                ++i;
                continue;
            }
            if (address_data) {
                if (((regs >> (reg * 4)) & 15u) == 14u && (at[8] & 0xFEu) == 0x4Cu) found(unsigned(d[0] & 511u));
                if (++reg >= nreg) {
                    reg = 0;
                    if (++loop >= nloop) active = false;
                }
                ++i;
                continue;
            }
            const std::uint64_t each = flg >= 2 ? 1 : nreg, per = flg == 1 ? 2 : 1;      // values per loop and per quadword
            const std::uint64_t done = loop * each + reg, left = nloop * each - done, need = (left + per - 1) / per;
            if (need <= qwc - i) {
                i += std::uint32_t(need);
                active = false;
            } else {
                const std::uint64_t now = done + (qwc - i) * per;
                loop = std::uint32_t(now / each);
                reg = std::uint32_t(now % each);
                i = qwc;
            }
        }
    }
};

// The messages of one picture as they came from the guest's thread.
struct Stream {
    struct Message { Type type; std::uint32_t arg0, arg1; std::size_t at; };
    std::vector<Message> list;
    std::vector<std::uint8_t> bytes;
    bool whole = true;
    int slot = 0;                                   // for vif::keep
    void clear() { list.clear(); bytes.clear(); whole = true; }
    void add(Type type, std::uint32_t arg0, std::uint32_t arg1, const void *data, std::size_t size) {
        if (!whole) return;
        if (bytes.size() + size > kMost) { clear(); whole = false; return; }
        list.push_back({type, arg0, arg1, bytes.size()});
        const auto *p = static_cast<const std::uint8_t *>(data);
        bytes.insert(bytes.end(), p, p + size);
    }
    void drop(std::size_t count) {
        while (count-- && !list.empty()) {
            bytes.resize(list.back().at);
            list.pop_back();
        }
    }
};

inline std::array<Path, 4> paths{};
inline Stream stream{}, before{{}, {}, true, 1};    // this picture, and the one before it if that was left out
inline Stream::Message now{};                       // the message at work, and its data
inline const void *now_data = nullptr;
inline std::size_t now_size = 0;
inline std::uint8_t now_copy[kLead];
inline Stream lead;                                 // the messages since VIF1 and the packets were complete, without the one at work
inline bool clean = false;                          // they are all here, and none of them has uploaded code
inline std::bitset<512> buffers, buffers_before;    // drawn into by this picture and by the one before
inline bool on = false, playing = false, copied = false, odd = false;
inline unsigned row = 0, last = ~0u, programs = 0, usual = 0, big = 0;
inline std::uint64_t since = 0;                     // the field in which this picture began

inline bool keeping() { return on || !before.list.empty(); }
inline void tell(bool out) { ps2::gs::queue::render().post(ps2::gs::queue::kPicture, on = out, 0, nullptr, 0); }

// A new picture begins, inside the message at work.
inline void begin() {
    big = programs >= kBig ? big + 1 : 0;
    usual = programs;
    row = on ? row + 1 : 0;
    const std::size_t shared = clean ? lead.list.size() : 0;             // these and the message at work belong to the new one
    if (keeping()) stream.drop(shared + 1);
    before.clear();
    if (on) std::swap(stream, before);
    stream.clear();
    tell(clean && copied && big >= kBigRow && frame_drop::steady.load(std::memory_order_relaxed) && frame_drop::leave_out(ps2::gs::pictures_waiting(), row));
    if (on) ps2::vif::keep(stream.slot);
    if (keeping()) {
        for (std::size_t i = 0; i < shared; ++i) {
            const auto &m = lead.list[i];
            stream.add(m.type, m.arg0, m.arg1, lead.bytes.data() + m.at, (i + 1 < shared ? lead.list[i + 1].at : lead.bytes.size()) - m.at);
        }
        stream.add(now.type, now.arg0, now.arg1, now_data, now_size);
    }
    programs = 0;
    copied = odd = false;
    buffers_before = buffers;
    buffers.reset();
    since = ps2::frames_run();
}

inline void frame(unsigned fbp) {
    const unsigned shown = frame_drop::page.load(std::memory_order_relaxed);
    if (last == shown && fbp != shown && !playing) begin();
    last = fbp;
    buffers.set(fbp);
    odd |= !buffers_before.test(fbp);
}

inline void scan(int path, const std::uint8_t *data, std::uint32_t qwc) {
    if (frame_drop::early && path >= 1 && path <= 3) paths[path].follow(data, qwc, frame);
}

inline bool complete() { return ps2::vif::at_rest() && !paths[1].active && !paths[2].active && !paths[3].active; }

inline void play(const Stream &s) {
    for (const auto &m : s.list) {
        const std::uint8_t *data = s.bytes.data() + m.at;
        if (m.type == ps2::gs::queue::kVif1) ps2::vif::transfer_words(1, reinterpret_cast<const std::uint32_t *>(data), m.arg0);
        else if (m.type == ps2::gs::queue::kVif1Write) ps2::vif::write(1, m.arg0, m.arg1);
        else if (m.type == ps2::gs::queue::kGif) ps2::gif::transfer(int(m.arg0), data, m.arg1);
        else ps2::gif::vif1_idle();
    }
}

// Draw after all what was left out.
inline void make_up() {
    tell(false);
    playing = true;
    if (before.whole && stream.whole && complete() && ps2::vif::restore(before.list.empty() ? stream.slot : before.slot)) {
        play(before);
        play(stream);
        ++frame_drop::made_up;
    }
    playing = false;
    before.clear();
    stream.clear();
    big = 0;
}

// Every message for VIF1 and PATH3, before the vector thread works on it.
inline void message(Type type, std::uint32_t arg0, std::uint32_t arg1, const void *data, std::size_t size) {
    if (playing || !frame_drop::early || ps2::gs::queue::role() != ps2::gs::queue::Role::Vu) return;
    if (on && ps2::frames_run() - since > kLongest) make_up();
    const unsigned shown = frame_drop::page.load(std::memory_order_relaxed);
    if (type == ps2::gs::queue::kGif && arg0 == 3 && last != shown) {
        bool copy = false;
        Path(paths[3]).follow(static_cast<const std::uint8_t *>(data), arg1, [&](unsigned fbp) { copy |= fbp == shown; });
        if (copy) {
            copied = true;
            if (keeping() && (programs * 2 < usual || (on && odd))) make_up();
        }
    }
    if (!on && programs * 2 >= usual) before.clear();       // a drawn picture of the usual size: nothing is missing
    if (complete()) {
        lead.clear();
        clean = true;
        ps2::vif::note_registers();
    } else if (now_size <= kLead) {
        lead.list.push_back({now.type, now.arg0, now.arg1, lead.bytes.size()});
        lead.bytes.insert(lead.bytes.end(), now_copy, now_copy + now_size);
    } else {
        clean = false;
    }
    now = {type, arg0, arg1, 0};
    now_data = data;
    now_size = size;
    if (size && size <= kLead) std::memcpy(now_copy, data, size);        // the queue takes a message back after its work
    if (keeping()) stream.add(type, arg0, arg1, data, size);
}

// A depth buffer that goes back untouched comes as a ticket, which is good for one use.
inline void ticket() { if (!playing) stream.whole = false; }

// New code for VU1.
inline void uploaded() { clean = false; }

// VIF1 starts a program. True: leave it out.
inline bool program(bool resumes) {
    static bool left = false;
    if (!playing) ++programs;
    if (on) return ++frame_drop::programs, left = true;
    if (resumes && left) ++frame_drop::resumed;
    return left = false;
}
}
