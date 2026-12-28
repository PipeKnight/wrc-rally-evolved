#pragma once
#include "ps2/system.hpp"

// The card file must only ever hold whole saves. The runtime writes it 50 fields after the game's last change of the card. When the app is paused,
// closed or loses its audio device before that, the game goes on, unseen, silent and without input, until the card is written, and stops then.
namespace ps2 { bool memory_card_unsaved(); }     // prepare.py adds it to the backend

namespace mobile {
struct SaveFirst {
    int most = 400;                               // fields: 8 seconds in a 50 Hz game, 6.7 in a 60 Hz one. Android freezes an app in the background after about ten
    int fields = 0;
    bool gave_up = false;                         // true in the one field in which the limit is reached
    // Once a field. leaving: the app is paused or closing. True while the game has to go on for the sake of the card.
    bool operator()(bool leaving) {
        gave_up = false;
        if (!leaving) fields = 0;
        if (!leaving || !ps2::memory_card_unsaved()) return false;
        if (fields < most) return ++fields;
        gave_up = fields++ == most;
        return false;
    }
};

// At the end of a session, in place of ps2::flush_memory_card: a card still unsaved now may hold half a save. It goes beside the card file
// (card.crash.ps2), never over it. Returns what to say about it, or null.
inline const char *card_at_end() {
    if (!ps2::memory_card_unsaved()) return nullptr;
    const char *where = nullptr;
    return ps2::save_memory_card_after_crash(&where) == 1 ? "Card: the session ended during a save. The card file keeps the last whole save; the unfinished card lies beside it."
                                                          : "Card: the session ended during a save. The card file keeps the last whole save.";
}
}
