// c++ -std=c++20 -Iapp -Igames/txrz edition_test.cpp, with the runtime of any prepared game behind ps2/disc.hpp
#include "edition.hpp"
#include "game.hpp"
#include <cstdio>
#include <cstdlib>

static void check(bool ok, const char *what) {
    if (!ok) { std::fprintf(stderr, "edition: %s\n", what); std::exit(1); }
}
int main() {
    using mobile::edition;
    const auto usa = edition("BOOT2 = cdrom0:\\SLUS_211.82;1\r\nVER = 1.02\r\nVMODE = NTSC\r\nHDDUNITPOWER = NICHDD\r\n", "SLUS_211.82");
    check(usa.serial == "SLUS-21182" && usa.version == "1.02" && !usa.pal, "American disc");
    const auto europe = edition("BOOT2 = cdrom0:\\SLES_530.87;1\r\nVER = 1.01\r\nVMODE = PAL\r\n", "SLES_530.87");
    check(europe.serial == "SLES-53087" && europe.version == "1.01" && europe.pal, "European disc");
    check(edition("vmode=pal\nver=2", "sles_530.87").pal && edition("vmode=pal\nver=2", "sles_530.87").version == "2", "small letters, no spaces, no last line end");
    check(edition("BOOT2 = x\n", "SLES_530.88").pal && !edition("BOOT2 = x\n", "SLPM_668.81").pal, "no VMODE");
    check(!edition("VMODE = NTSC\n", "SLES_530.87").pal, "a European disc with a 60 Hz mark");
    check(edition("VMODE = SECAM\n", "SLES_530.87").pal && !edition("VMODE = \n", "SLUS_211.82").pal, "a mode that nobody knows");
    check(edition("", "HOMEBREW.ELF").serial == "HOMEBREW.ELF" && edition("", "").serial.empty(), "other names");
    check(edition("", "A\xff\n.B").serial == "A??.B", "bytes that are no letters");
    check(edition(std::string("VER = \x01\xff<b>\n") + std::string(70000, 'A'), std::string(500, 'x')).serial.size() == 32, "rubbish");
    check(edition("VER = 12345678901234567890\n", "a").version.size() == 16, "a long version");
    const auto loader = edition("BOOT2=cdrom0:\\LOADER.00;1\r\nVER=1.00\r\nVMODE=PAL\r\n", "LOADER.00");
    const auto game = mobile::behind(loader, "SLUS-21394");
    check(loader.pal && !game.pal && game.serial == "SLUS-21394" && game.version == "1.00", "an American game behind a selector");
    check(mobile::behind(usa, "SLES-50115").pal, "a European game behind a selector");
    struct Row { const char *sha256; int n; };
    static constexpr Row rows[] = {{"aa", 1}, {"bb", 2}};
    check(mobile::find(rows, "aa")->n == 1 && mobile::find(rows, "bb")->n == 2, "each program finds its own row");
    check(!mobile::find(rows, "a") && !mobile::find(rows, "") && !mobile::find(rows, "cc"), "no row for an unknown program");
    for (const auto &p : mobile::programs) check(std::string(p.sha256).size() == 64 && mobile::find(mobile::programs, p.sha256) == &p, "a double or broken row");
    const auto words = mobile::refusal(usa, "0123456789abcdef", mobile::tried, true);
    check(words.find("SLUS-21182, version 1.02 (program 01234567)") != words.npos && words.find(mobile::tried) != words.npos, "the refusal names the disc");
    check(words.find("not in the app yet") != words.npos, "a missing edition");
    check(mobile::refusal(usa, "0123456789abcdef", mobile::tried, false).find("not look like a disc of this game. The app plays ") != words.npos, "another game");
    std::puts("edition: ok");
}
