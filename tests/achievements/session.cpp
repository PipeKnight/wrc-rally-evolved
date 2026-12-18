// Run with the real client library and the test transport only. No account or network.
#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include "ra_http.hpp"
#include <rc_consoles.h>
namespace ra {
inline std::atomic<int> sends{}, awards{}, starts{};
inline int mode;
inline Response mock(const std::string& url, const std::string& form, const std::string& ua) {
    ++sends;
    assert(official(url) && ua.find("Recomp/") != std::string::npos);
    if (form.starts_with("r=login2&")) {
        assert(form.find("&p=test%24") != std::string::npos);
        if (mode == 1) return {};
        if (mode == 2) return {200, R"({"Success":false,"Error":"Invalid credentials"})"};
        return {200,R"({"Success":true,"User":"Test","Token":"Mock","Score":0,"SoftcoreScore":0,"Messages":0,"Permissions":1,"AccountType":"Registered"})"};
    }
    if (form.starts_with("r=achievementsets&")) {
        assert(form.find("&t=Mock") != std::string::npos);
        if (mode == 4) return {200,R"({"Success":false,"Error":"No game found","Code":"not_found"})"};
        std::string id = mode == 3 ? "9999999" : TEST_ID;
        std::string desc = mode == 3 ? "Other" : TEST_TITLE;
        std::string item = R"({"ID":123,"Title":"Trial","Description":"One","Flags":3,"Points":5,"MemAddr":"0xH0001=3","Author":"Test","BadgeName":"00001","Created":1367266583,"Modified":1376929305})";
        return {200, R"({"Success":true,"GameId":)" + id + R"(,"Title":")" + desc +
            R"(","ConsoleId":21,"ImageIconUrl":"https://example.invalid/icon.png","RichPresenceGameId":)" + id +
            R"(,"RichPresencePatch":"","Sets":[{"AchievementSetId":999,"GameId":)" + id +
            R"(,"Title":null,"Type":"core","ImageIconUrl":"https://example.invalid/icon.png","Achievements":[)" +
            (mode == 5 ? "" : item) + R"(],"Leaderboards":[]}]})"};
    }
    if (form.starts_with("r=startsession&")) {
        ++starts;
        assert(form.find("&h=0") != std::string::npos);
        return {200,R"({"Success":true,"Unlocks":[],"HardcoreUnlocks":[],"ServerNow":1234567890})"};
    }
    if (form.starts_with("r=awardachievement&")) {
        assert(form.find("&a=123&h=0") != std::string::npos);
        ++awards;
        return {200,R"({"Success":true,"Score":0,"SoftcoreScore":5,"AchievementID":123,"AchievementsRemaining":0})"};
    }
    assert(false);
    return {};
}
}
#define request mock
#include "ra_client.hpp"
#undef request
namespace ps2 {
std::uint8_t g_ram[kRamSize]{};
std::uint8_t g_spr[kScratchpadSize]{};
}
int main(int argc, char** argv) {
    using namespace ra;
#ifdef __APPLE__
    static_assert(sizeof(long) >= 8, "PS2 disc offsets require 64-bit file positions");
    Curl curl;
    assert(curl.ready);
    auto handle = curl.open();
    assert(handle);
    curl.close(handle);
    assert(std::string(agent).find("macOS arm64") != std::string::npos);
#endif
    assert(argc == 2 && !official("http://retroachievements.org/") &&
        !official("https://retroachievements.org.invalid/") && !official("https://retroachievements.org@localhost/"));
    const std::string iso = argv[1];
    auto step = [&](bool restored=false) {
        session.frame(iso, restored);
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    };
    step();
    assert(!sends);
    session.begin("Test","test$");
    step(true);
    assert(!session.active && !sends);
    for (mode=1; mode<=5; ++mode) {
        auto n = starts.load();
        session.begin("Test","test$");
        for (int i=0; i<30000 && session.active; ++i) step();
        assert(!session.active && session.password.empty() && !awards);
        if (mode <= 4) assert(n == starts);
        printf("case %d %s\n", mode, session.notices.back().c_str());
    }
    mode = 0;
    for (int cycle=0; cycle<2; ++cycle) {
        ps2::g_ram[1] = 0;
        session.begin("Test","test$");
        for (int i=0; i<30000 && session.active && !session.playing; ++i) step();
        if (!session.playing) fprintf(stderr, "Failure %s\n", session.notices.back().c_str());
        assert(session.playing && !rc_client_get_hardcore_enabled(session.client));
        step();
        ps2::g_ram[1] = 3;
        if (cycle) step(true);
        for (int i=0; i<30; ++i) step();
        assert(awards == 1);
        if (!cycle) {
            assert(session.notices.size() >= 2 && session.notices[1].find("Trial") != std::string::npos);
            session.command(true);
            step();
        }
        assert(!session.active);
    }
    puts("PASS");
}
