# Features

## Install (`volvex install`)

```sh
uv run volvex install
```

The equivalent of `make install`. It does the following in order and is safe to run any number of times (run it again after an update or after moving the folder).

1. Build the UI (`npm ci` and `npm run build` in `ui/`. Requires Node.js. `npm ci` installs exactly what the lockfile says and does not rewrite it).
2. Download VOICEVOX if it is missing (about 1.8 GB. The official downloader shows its terms of use in the terminal and asks for consent. If you do not agree, setup continues without a voice).
3. Add the app. On Windows, create "Volvex" in the Start menu (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Volvex.lnk`). It points to `volvex-app` (`.venv\Scripts\volvex-app.exe`), the launcher of this checkout's environment that opens no console, and opens the window. The icon is `ui/public/volvex.ico`. Output is written to `~/.volvex/app.log`. On macOS, write `~/Applications/Volvex.app` (shown in Launchpad and Spotlight), a bundle whose executable is a shell script that runs `.venv/bin/volvex-app` with the `PATH` of the terminal that ran the install (apps opened from Finder get a minimal `PATH`, where the agent CLIs are not found). Its icon `Volvex.icns` is made from `ui/public/volvex-mac.png`, and its `Info.plist` carries the microphone usage description that macOS shows when asking for access. The Dock shows Volvex, but the microphone permission is granted to the Python that `volvex-app` runs on (e.g. `python3.14`), since the launcher `exec`s it. Output is written to `~/.volvex/app.log` here too.

While Volvex is running, `uv` cannot replace the files in `.venv`, so close it before running this.

## App (`volvex app`)

Open it from "Volvex" in the Start menu (Windows) or Launchpad (macOS), or with the following command.

```sh
uv run volvex app              # Open the Volvex window
uv run volvex app --browser    # Open the same UI in the default browser
uv run volvex app --headless   # Only print the URL
uv run volvex app --port 8765  # Port to listen on (default: any free port)
uv run volvex app --dev        # Serve the UI from source and apply changes on save (for development; requires Node.js and npm install in ui/)
```

### Screen

| Area | Contents |
|---|---|
| Top bar | Talk mode (Off / Auto / Always), Settings, show/hide for the left and right panes (Sessions and the transcript). When the connection to the server drops, a red strip (Disconnected from Volvex — reconnecting…) appears below it and nothing can be operated until it reconnects |
| Left | New session and Sessions (the session list. Past sessions stay listed after Volvex restarts. Archived sessions are grouped in the collapsed Archived (N) section at the bottom and can be seen by expanding it) |
| Center | At the top, the state of the displayed meeting (meeting name, agent, delivery `channel` / `terminal`, ● Listen / ● Talk, pending items, working directory. Hovering also shows the transcript location and the files saved by the wrap-up. "Wrapping up" during the wrap-up), ■ Speaking – stop (only while a live session is displayed), End session (Finish now during the wrap-up; Resume and Archive / Unarchive for a closed session). Below that, the agent terminal (you can type into it directly. For a closed session it does not accept input and is slightly dimmed) |
| Right | The transcript. At the top, pause/resume listening (only while a live session or a session being wrapped up is displayed); at the bottom, Follow latest (follow the newest lines. Scrolling up turns it OFF; turning it ON jumps to the bottom) and **Send now** |
| Dividers | Drag the line between a side pane and the center to change its width (180-640 px). Widths and show/hide state are saved per browser (localStorage) |
| Bottom | Devices for Others' voice and Your voice, language |

### Meeting flow

1. **New session**: choose a title, working directory and agent. The working directory has no default, and the session cannot start until one is chosen. The candidates are recently used folders and folders trusted in Claude Code / Codex (excluding hidden folders and anything under AppData). For anything else, browse from the home folder and drives with "Choose another folder…". The agent runs there. Listening starts as soon as the session starts, and the agent launches in the center terminal. The user answers the agent's own dialogs (folder trust, updates, approvals, Claude's development channel confirmation).
2. During the meeting:
   - When a keyword (default: AI, Claude / クロード, Codex / コーデックス, ChatGPT / チャットGPT) is heard, all unsent utterances are sent together. English keywords match only as whole words (`AI` does not react to `said`).
   - When periodic sending is ON, unsent utterances are sent at a fixed interval (to keep the agent informed; the agent does not speak).
   - Whatever the trigger, sending waits until human speech has paused for a set time (default 2 seconds). A sentence still being spoken goes out as one message.
   - **Talk mode** (top bar): the AI is either in Listen (does not speak) or Talk (may speak). `Off` is always Listen: the AI does not speak and replies in text. `Auto` enters Talk when a keyword is heard or on Send now, and returns to Listen after a set time without exchanges. In Talk it stays silent when in doubt. `Always` is always Talk and answers every turn (speaks when in doubt). During Talk, utterances are delivered even without a keyword.
   - **Send now** (the button at the bottom of the transcript; default Ctrl+Enter / ⌘+Enter): enters Talk and sends unsent utterances immediately without waiting. The agent decides whether to answer. To make it answer for sure, type in the terminal. **Stop speaking** (default Ctrl+. / ⌘+.): stops the AI's voice. The shortcuts work even when the terminal has focus.
   - Before a long answer, the agent states the gist and asks "Shall I go on?".
   - You can type instructions directly in the terminal. The agent reads the latest transcript before working, and saves its output following the working directory's rules.
3. **End session**: a confirmation dialog appears.
   - **End & wrap up**: asks the agent to wrap up. The agent decides from the session's content what record to keep (minutes for a meeting, a work log for development, and so on; nothing is also fine), and proposes the file location, name and content following the working directory's rules (CLAUDE.md, AGENTS.md, skills, existing record folders and their naming). Once the user approves or gives corrections, it writes the files and calls `finish_session`. When that reply finishes, Volvex exits the agent and closes the session. Listening continues during the wrap-up and the user's (`me`) utterances reach the agent, so you can also answer by voice (the agent also answers by voice unless Talk mode is Off). Listening stops when the session closes.
   - You can also ask the agent by voice, e.g. "Let's wrap it up here": the agent calls the MCP tool `end_session` and enters the same wrap-up as End & wrap up.
   - **End without wrap-up**: stops listening, transcribes the remaining utterances, then closes immediately, keeping only the transcript.
   - Even during a wrap-up, **Finish now** closes without waiting. The session list shows wrapping up… / wrapped up / no wrap-up / wrap-up unfinished.
4. **Resume** (a closed session, when no other session is running): reopens the same session. The agent starts from where its previous conversation left off, in the same working directory with the same launch command (Claude uses `--resume`, Codex uses `resume`), and listening starts. If the agent never got a message in that session (so it saved no conversation), it starts a new conversation. The transcript is appended to the same record folder with continued numbering. The agent is told that the session was resumed. Use it to continue development or to look back on a meeting.
5. **Archive** (a closed session; appears when you hover over the item in the list): moves it into Archived below the list. Records are not deleted. **Unarchive** returns it to the list. A resumed session also returns to the list.

### Settings

Changes are saved and applied immediately (even while listening). Choosing a category on the left shows its items on the right (only the right side scrolls). Hovering over an item's name shows its description.

| Category | Items |
|---|---|
| Audio | The audio routing diagram (below). The left is the sound coming into Volvex (IN), the right is the sound Volvex sends out (OUT), and the center is inside Volvex. Choose devices at the nodes: Others' voice (the speakers the meeting plays on, whose sound is captured: loopback on Windows, a process tap on macOS; virtual cables are not offered), Your voice (the microphone; virtual cables are not offered), To others (the virtual microphone. Placed at the same height as Your voice, with a straight line between them. Only virtual cable inputs can be chosen. `""` = auto-detect. Hovering over each node's name shows a description (for To others, a hint to choose the other end of the virtual cable as the meeting app's microphone; device names are not shown because they differ by OS)). A knife switch on the line from Agent voice to To you (whether to also play the AI's voice to yourself. When ON the lever connects to the line; when OFF it is raised. It plays on the Others' voice speakers). The default entry of a device selector shows the actual device name. Each node stacks its name, a level meter (every 0.1 seconds while open; Others' voice only while listening) and the device vertically. The diagram shrinks to fit the column width (no horizontal scrolling). Lines are solid while flowing, gray dotted when stopped, and red dotted when failing. Warnings and Refresh devices below |
| Transcript | Language (`ja` / `en` / `auto`), Style (`clean` / `verbatim`), Utterance gap (silence that separates utterances, seconds) |
| Behavior | Sending trigger: Keyword (ON/OFF and the keyword list. One word per line, × to delete, add in the field below), Periodic (ON/OFF and the interval, seconds). Timing: Wait for pause (pause in speech to wait for before sending, seconds), Back to Listen after (time until returning to Listen after entering Talk in Auto or after the AI's voice stops, seconds) |
| Voice | Voice, Speed, Test voice (plays only on your own speakers) |
| Shortcuts | One per line: Send now, Stop speaking (click the field, then press the keys. Esc cancels) |

```mermaid
flowchart LR
  subgraph IN
    MA[Others' voice<br/>what the speaker plays]
    MIC[Your voice<br/>microphone]
  end
  subgraph Volvex
    TR[Transcript]
    AV[Agent voice]
    MIX((+))
  end
  subgraph OUT
    VM[To others<br/>virtual microphone]
    YOU[To you<br/>Others' voice speakers]
  end
  MA --> TR
  MIC --> TR
  MIC --> MIX
  AV --> MIX --> VM --> APP[Meeting app microphone<br/>CABLE Output]
  AV -- To you --> YOU
```

Audio warnings: the chosen Others' voice or Your voice device is not connected (the list is read when Settings opens or on Refresh devices; it is not updated on its own); the virtual microphone cannot be opened; Others' voice or Your voice is a virtual device (when "Default" points to a virtual cable; the Windows default speaker itself is not checked); dropouts in the microphone path (the total of underruns and dropped chunks in the last 10 seconds; shown only while it continues). On Windows, a reminder to turn OFF "Listen to this device" is always shown. Opening Settings or Refresh devices reopens the route if one of its streams failed or the devices it would use changed (e.g. the default microphone moved to another one after an unplug): after plugging a device in or out, press Refresh devices.

## MCP tools for the agent

| Tool | Description |
|---|---|
| `speak(text)` | Speaks aloud. Refuses if Talk is `off`. Recorded in the transcript as `ai` |
| `get_transcript(start=0, limit=40)` | Returns utterances as `#number [HH:MM:SS] speaker: text`. Omitting `start` returns the most recent ones; walking from `start=1` covers the whole transcript (at most 200 per call) |
| `end_session()` | Ends the session at the user's request and enters the wrap-up. Returns the wrap-up instructions. Refuses if the session is not live |
| `finish_session(files)` | Reports that the wrap-up is done (paths of the written files). Refuses before a wrap-up has been requested |

## Command line

```sh
uv run volvex devices                       # List speakers / microphones (* marks the default)
uv run volvex listen                        # Transcribe to the console without the UI
uv run volvex listen --save-segments DIR    # Also save a WAV per utterance
uv run volvex bench DIR                     # Measure transcription speed on the CPU
uv run volvex voice-test "こんにちは"            # Speak with the configured voice
```

`listen` and `bench` accept `--model` (a Hugging Face model ID; when given, the latest revision is used), `--language`, `--mode` and `--dtype`. `listen` also accepts `--speaker`, `--mic`, `--no-mic`, `--min-silence`, `--log-dir` and `--no-log`.

## Settings file

`~/.volvex/config.toml` (created with defaults on first launch; `VOLVEX_HOME` changes the folder). Changes from the app are written back with comments preserved.

| Key | Description |
|---|---|
| `[audio] speaker` / `mic` | Part of a device name (`""` = default) |
| `[audio] language` / `mode` / `min_silence` | Transcription language, `clean` / `verbatim`, silence that separates utterances (seconds) |
| `[behavior] talk` | `off` / `auto` / `always` |
| `[behavior] listen_after` | Seconds until returning to Listen in `auto` (after entering Talk or after the AI last spoke) |
| `[behavior] keyword` / `keywords` | Whether to send when a keyword is heard, and the keyword list |
| `[behavior] periodic` / `periodic_seconds` | Periodic sending and its interval (seconds) |
| `[behavior] pause_seconds` | After a trigger, send once human speech has paused for this many seconds (0.5-10) |
| `[keys] send` / `stop` | Shortcuts (e.g. `Mod+Enter`; `Mod` is Ctrl on Windows and Cmd on macOS) |
| `[sessions] recent` | Recently used working directories (managed by Volvex) |
| `[voice] style_id` / `speed` | VOICEVOX voice and speed |
| `[voice] threads` | CPU threads for synthesis (`0` = all cores; default 4). Changing it in Settings takes effect after a few seconds |
| `[voice] output` | Virtual microphone (`""` = auto-detect `CABLE Input` / `BlackHole`). While Volvex is running, the microphone and the AI's voice are continuously sent here |
| `[voice] monitor` | Whether to also play the AI's voice to yourself (on the `[audio] speaker` speakers) |
| `[voice] monitor_delay` | How many ms later you hear the AI's voice than the meeting does (0-1000, default 200), so that the meeting app's echo cancellation does not remove it |
| `[voice] dir` | Location of VOICEVOX (`""` = `~/.volvex/voicevox`) |
| `[voice.readings]` | Replacements applied before speech (e.g. `Claude = "クロード"`) |
| `[wrap_up] instructions` | The wrap-up request text (`{title}`) |
| `[[agents]]` | `name`, `kind` (`claude` / `codex`), `command` |

## Where data is stored

| Location | Contents |
|---|---|
| `~/.volvex/sessions/<YYYY-MM-DD-HHMM>-<title>/` | `transcript.md`, `transcript.jsonl`, `session.json` (used for the list and Resume: title, working directory, agent and launch command, the agent's conversation ID, wrap-up state, saved files, whether archived) |
| Inside the working directory | Records written by the agent during the wrap-up (location and name are agreed with the user) |
| `~/.volvex/config.toml` | Settings |
| `~/.volvex/run/<id>/` | MCP config passed to the agent (including the channel endpoint) and its instructions (deleted when the meeting ends) |
| `~/.volvex/voicevox/` | VOICEVOX runtime, voices and dictionary |
| `~/.volvex/app.log` | Output when opened from the Start menu or Launchpad (overwritten on each launch). Error popups are also written there, or to the terminal that ran `volvex app`, with the details (tracebacks) that the popups leave out |
| `~/.cache/huggingface/hub/` | Transcription model |
