# Windows check after the macOS work

The commits after `930acf9` were made and tested on macOS only. This list is what to check on
Windows before calling them done. Delete this file once every item is checked (record anything
decided in `decisions.md`).

## Changes that touch Windows

| Change | Commit | What could break |
| --- | --- | --- |
| The transcription capture (`SoundcardSource`) and the router's microphone capture no longer set a buffer size (were 512 and `CHUNK`); WASAPI now uses its default period | Share the audio devices with other clients on macOS | Capture errors, more latency, dropouts in the microphone path |
| `find_loopback` became `loopback_source`, which returns the WASAPI loopback source as before | Capture the meeting audio on macOS with a process tap | "others" not captured, wrong speaker |
| The UI socket opens after its listeners subscribe | Open the UI socket only after its listeners subscribe | The window stays "Disconnected from Volvex" |
| The "Listen to this device" hint is shown only when `navigator.platform` matches `Win` | Show the Listen to this device hint only on Windows | The hint is missing on Windows |
| Warning when the chosen speaker or microphone is not connected; a short popup when listening cannot find it | Warn when a chosen audio device is not connected | False warnings (names are matched as substrings, case-insensitive) |
| Error popups show one line; tracebacks go to the terminal or `~/.volvex/app.log` | Keep tracebacks out of error popups | Popups or the log fail on a cp932 console (the messages use “ ” and →) |
| The listening popup lists `others -> device` and `me -> device` one per line | List the listening devices one per line | — |
| `volvex install` was split into `_add_app` → `_start_menu` / `_mac_app` | Add Volvex to Applications on macOS | The Start menu entry is not created |

## Checks

1. `uv sync`, `uv run pytest`, `uv run ruff check src tests`, `cd ui && npm run build`.
2. `uv run volvex install`: the Start menu entry is created and opens Volvex with the
   `volvex.ico` icon on the taskbar.
3. Open Volvex about 10 times: it never stays on "Disconnected from Volvex".
4. Start a session: the popup lists both devices on two lines; "others" (play a video) and "me"
   (speak) are both transcribed with no error popups and no extra delay.
5. Settings → Audio: the "Listen to this device" hint is shown; the meters move; **Test voice**
   is heard in the headphones and reaches CABLE Output (e.g. Sound control panel → Recording →
   CABLE Output level); the dropout counters stay near 0 while speaking for a minute.
6. Choose a USB microphone, unplug it, press **Refresh devices**: Settings shows
   `Your voice: “…” is not connected.` Starting a session then shows a one-line popup ending
   with "Choose another in Settings → Audio." Plug it back in: the warning goes away after
   **Refresh devices**.
7. Unplug and plug the microphone or headphones while listening. On macOS this once failed on
   stale device ids (fixed by looking the speaker up by name in `volvex-tap`); note whether
   Windows recovers, and whether the error popup is short with the details in the log.
8. Trigger an error from `uv run volvex app` in a Windows Terminal and from the Start menu
   entry: the popup has no traceback; the terminal or `~/.volvex/app.log` has it, with the
   quotes and arrows printed correctly.
9. A Teams test call with Teams' microphone set to CABLE Output: the agent's voice is heard.

## Still open on macOS

- A real meeting (Teams test call with BlackHole 2ch as the microphone) is not checked.
- Volvex.app from Launchpad: check that the Dock shows Volvex with its icon, that macOS asks for
  the microphone on behalf of Volvex, and that `claude` starts from the app.
