// new_card_test OUT.ps2 [UNIX_TIME]: makes the card, then checks that make() never replaces anything.
#include "new_card.hpp"
#include <cstdio>
#include <cstdlib>
namespace fs = std::filesystem;
#define CHECK(x) do { if (!(x)) { std::fprintf(stderr, "line %d: %s\n", __LINE__, #x); return 1; } } while (0)

int main(int argc, char **argv) {
    CHECK(argc >= 2);
    const std::time_t now = argc > 2 ? std::atoll(argv[2]) : 1700000000;
    const std::string card = argv[1];
    const auto write = [](const fs::path &p, const char *text) { std::ofstream(p, std::ios::binary) << text; };
    CHECK(new_card::make(card, now));
    CHECK(fs::file_size(card) == new_card::Raw * new_card::Pages && !fs::exists(card + ".new"));
    CHECK(!new_card::make(card, now));                                           // a card that is there stays
    const fs::path dir = card + ".test";
    CHECK(fs::create_directory(dir));
    const auto at = [&](const char *name) { return (dir / name).string(); };
    write(at("a.ps2"), "");                                                      // even an empty file
    CHECK(!new_card::make(at("a.ps2"), now) && fs::file_size(at("a.ps2")) == 0);
    fs::create_directory(at("b.backups"));                                       // its backups can restore it
    CHECK(!new_card::make(at("b.ps2"), now) && !fs::exists(at("b.ps2")));
    write(at("c.fresh.ps2"), "x");
    CHECK(!new_card::make(at("c.ps2"), now) && !fs::exists(at("c.ps2")));
    CHECK(!new_card::make((dir / "none" / "d.ps2").string(), now));              // a folder that is not there
    write(at("e.ps2.lock"), "x");                                                // a lock alone is no card
    CHECK(new_card::make(at("e.ps2"), now) && fs::file_size(at("e.ps2")) == fs::file_size(card));
    fs::remove_all(dir);
    std::puts("new card: made once, nothing replaced");
}
