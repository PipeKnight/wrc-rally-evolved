// What a disc says about its edition in SYSTEM.CNF: serial number, version and field rate.
// This never decides whether the app can run the disc. The boot program does (game.hpp).
#pragma once
#include <algorithm>
#include <cctype>
#include <string>

namespace mobile {
struct Edition {
    std::string serial, version = "unknown";
    bool pal = false;
};
// `config` is the text of SYSTEM.CNF, `file` the name of the boot program, such as SLES_530.87.
inline Edition edition(const std::string &config, std::string file) {
    const auto value = [&](const std::string &key) -> std::string {
        for (size_t at = 0; at < config.size();) {
            const auto end = std::min(config.find_first_of("\r\n", at), config.size());
            std::string word, text;
            bool right = false;
            for (; at < end; ++at) {
                const auto c = static_cast<unsigned char>(config[at]);
                if (c == '=' && !right) right = true;
                else if (c > ' ' && c < 127) (right ? text : word) += char(std::toupper(c));
            }
            if (right && word == key) return text.substr(0, 16);
            at = end + 1;
        }
        return {};
    };
    Edition found;
    for (char &c : file) c = c > ' ' && c < 127 ? char(std::toupper(static_cast<unsigned char>(c))) : '?';       // Java takes no broken UTF-8
    found.serial = file.size() == 11 && file[4] == '_' && file[8] == '.' ? file.substr(0, 4) + "-" + file.substr(5, 3) + file.substr(9) : file.substr(0, 32);
    if (auto text = value("VER"); !text.empty()) found.version = text;
    const auto mode = value("VMODE");
    // Without a word on it a European disc is a 50 Hz one, as in the desktop versions.
    found.pal = mode == "PAL" || (mode != "NTSC" && (file.rfind("SLES", 0) == 0 || file.rfind("SCES", 0) == 0));
    return found;
}
// A disc that starts a selector says in SYSTEM.CNF what the selector is. The game behind it has its own number, and the field rate follows that.
inline Edition behind(Edition disc, const std::string &serial) {
    disc.serial = serial;
    disc.pal = serial.rfind("SLES", 0) == 0 || serial.rfind("SCES", 0) == 0;
    return disc;
}
// The row of `programs` with this SHA-256, or nullptr.
template <class Program, std::size_t N> const Program *find(const Program (&programs)[N], const std::string &sha256) {
    for (const auto &p : programs) if (sha256 == p.sha256) return &p;
    return nullptr;
}
// The digits let a player's report name an edition that is still missing.
// `archives`: the disc has the files of this game.
inline std::string refusal(const Edition &disc, const std::string &sha256, const std::string &tried, bool archives) {
    return "This disc is " + disc.serial + ", version " + disc.version + " (program " + sha256.substr(0, 8) + ").\n" +
           (archives ? "This edition is not in the app yet." : "It does not look like a disc of this game.") + " The app plays " + tried + ".";
}
}
