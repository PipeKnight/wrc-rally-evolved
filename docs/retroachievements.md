# RetroAchievements and race startup

This describes a local build from this revision. Earlier downloads do not include the client.

1. Boot your own PS2 disc normally. Use the in-game memory card to continue. Loading an emulator save state turns off achievements until restart.
2. At the game menu, close the keyboard or wheel setup overlay. Press **F10** in the game window. On keyboards with media keys try **Fn+F10**.
3. Enter your RetroAchievements username, press Enter, type your password in the masked field and press Enter again. Escape or loss of focus cancels entry. Typing does not pause the game. Sign in before entering a race.
4. Check for the Casual progress count. Press F10 again for progress or **Shift+F10** to sign out. Leave the game running if an offline notice indicates pending requests. Exiting ends the session and can discard unsent awards.

The client is opt-in. The game sends the sign-in request, local disc identifier, play session and achievement activity to RetroAchievements over HTTPS. The launcher does not need your password. Credentials are held in memory during sign-in and the session token stays in the process. Never include a password, token or full process dump in a support report. Hardcore and competitive submissions are disabled.

The [official catalog](https://retroachievements.org/) determines which PS2 releases have published achievements. A missing set or unrecognized revision does not affect game startup. A shared boot program can identify the wrong game. The client rejects mismatched game identities before starting a session. Do not copy a hash from another release.

## Build and troubleshooting

The windowed runner uses [rcheevos](https://github.com/RetroAchievements/rcheevos/tree/1376722fa59c223a7e7e79edc978e1c5fb6f74aa). Setup verifies the source archive before building it. To prepare offline, set RECOMP_RC_ARCHIVE to the full path of the [pinned source ZIP](https://codeload.github.com/RetroAchievements/rcheevos/zip/1376722fa59c223a7e7e79edc978e1c5fb6f74aa) before configuring. A missing or invalid archive leaves the game playable and F10 reports a missing client. Reconfigure and rebuild the runner with the verified dependency to enable sign-in. Windows uses WinHTTP. Linux requires libcurl.so.4 and macOS uses the system libcurl.

Low Spec modes and direct save-state starts wait for the mipmap shader during loading. This can lengthen startup while reducing the chance of an audio gap at the first textured frame. Set PS2_GS_WAIT_MIP=0 for the previous behavior or 1 to wait on all starts. This option does not address every source of frame stalls.
