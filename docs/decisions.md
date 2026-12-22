# Decision log

Do not rewrite past entries (except to fix names). Append new decisions at the end.

## 1. An approach that does not depend on the meeting tool (2026-12-11)

**Decision**: Sit between the client PC's speaker output and microphone input.

**Reason**: The only official way to receive real-time audio in Teams is a Graph media bot, which requires Azure registration and tenant admin approval, too heavy for a personal prototype. Official meeting integrations support only a limited set of services.

## 2. Technology choices for the "listen" stage (2026-12-11)

**Decision**: Python + uv, `soundcard` (WASAPI loopback), Silero VAD, local Cohere Transcribe 2 Nano (CPU). Capture the meeting audio and my own microphone separately from the start, as `others` / `me`.

**Reason**: Meeting audio never has to leave for an external service. On a PC without a GPU, Nano runs at an RTF of about 0.12.

**Rejected alternatives**: Cohere API (company rules and sending data outside), the 2B model (slow on CPU), a speaker diarization model (postponed).

## 3. The unit is the meeting, the working directory is the root (2026-12-11)

**Decision**: Create a record folder per meeting, and start the agent in the root.

**Reason**: Claude asks for trust confirmation for each new subfolder, so starting it in the record folder would show the prompt for every meeting.

## 4. Launch the agent from a configured command (2026-12-11)

**Decision**: Launch by appending Volvex's arguments to `command` in `[[agents]]`. Do not depend on any specific wrapper.

**Reason**: So that it works the same with plain `claude` / `codex` and with a wrapper that passes its arguments through.

## 5. GUI is pywebview + React (2026-12-11)

**Decision**: A Python backend and a React + xterm.js UI opened with pywebview.

**Rejected alternatives**: Rust / Tauri (we want the backend in Python).

## 6. Instructions are typed directly into the agent's TUI (2026-12-14)

**Decision**: Show the agent's TUI in the center and let the user type there. The separate instruction input field was removed. Volvex writes to the PTY only when the agent is idle, the input field is empty, and the user has not typed for 3 seconds.

## 7. Speech synthesis is VOICEVOX CORE (2026-12-12)

**Decision**: Use VOICEVOX CORE in-process. The virtual microphone is VB-CABLE (BlackHole on macOS), and my own microphone is fed into CABLE with Windows' "Listen to this device". The monitor is ON by default, and `others` capture is silenced while speaking.

**Reason**: The same mechanism works on Windows and macOS, and no separate app has to be started. Chosen after comparing speed and quality on CPU.

**Rejected alternatives**: Kokoro, Style-BERT-VITS2, Windows SAPI.

**Notes**: The synchronous API holds the GIL during synthesis, so use the asyncio API. A 3.5mm headset microphone picks up the headphone signal electrically, so use a different microphone (echo cancellation was not adopted).

## 8. Pin the transcription model revision (2026-12-15)

**Decision**: Load the Nano model with its revision pinned by `NANO_REVISION`.

**Reason**: The model on Hugging Face was updated frequently, and a new revision (about 0.9GB) was downloaded on every start. On Windows, symbolic links are not available, so each revision is copied in full.

**Rejected alternatives**: `HF_HUB_OFFLINE` (breaks the first run when there is no cache, and does not determine which revision is used).

## 9. How to deliver to the agent: Channels for Claude, PTY injection for Codex (2026-12-15)

**Decision**: Deliver to Claude through Channels (send `notifications/claude/channel` from a stdio MCP server that declares `claude/channel`). Use PTY injection for Codex and when Channels is not available.

**Background**: Sometimes a message did not arrive for minutes even though the name was recognized correctly. Comparing with the agent's conversation log showed that it was queued for sending but kept waiting because it misjudged the input field as not empty. The input suggestion Claude Code shows after replying is drawn in a gray text color (not dim), so a check that only looks at dim sees it as "has input". It was sent once the user typed and the suggestion disappeared.

The root difficulty is that the user's input and Volvex's sending compete for the same input field, and with PTY injection the sent text mixes into the history as "the user's message". Channels is a mechanism for pushing external events into a session, and anything that arrives while the agent is working is handed over together on the next turn.

**Rejected alternatives**
- Only improve PTY injection: needed for Codex, but the competition for the input field remains.
- Wake it with a hook's `asyncRewake`: not a combination described in the documentation.
- Build our own screen with the Agent SDK or the Codex app-server: means giving up the official TUI, and is a lot of work.
- External input to Codex: the documentation describes no way in from outside to a running TUI.

**Cost**: A custom Channels server requires `--dangerously-load-development-channels server:<name>`, which shows a confirmation on every start (answered by the user). Team / Enterprise requires the organization's `channelsEnabled`. It is a research preview and the spec may change.

**Improved PTY injection check**: Treat gray text and `Try "…"` as empty, and take the input field to be the `❯` line directly below the horizontal rule. For Codex, if text remains in the field after sending, send Enter again.

## 10. When to send, and Talk mode (2026-12-15)

**Decision**: Make when to send independent of how to deliver, with keywords, periodic sending (N seconds) and a shortcut each configurable. Replace "Agent may speak" with **Talk: Off / Auto / Always**.

| Option | Behavior |
|---|---|
| Off | Always Listen. Called by name, the message is delivered, but the AI does not speak and replies in text |
| Auto | Usually Listen. Enters Talk when called by name or via the shortcut, and returns to Listen if nothing follows for W seconds after the AI finishes speaking |
| Always | Always Talk. Sends human speech immediately, and the AI may also speak (for one-on-one development) |

**Reason**: We want the agent to ask "May I continue?" before a long explanation, but the reply "yes" does not contain the name. Sending speech immediately during Talk keeps the dialogue going.

**Rejected alternatives**
- Send after M seconds of silence: periodic sending and Talk mode are enough (YAGNI).
- Check the latest with `get_transcript` right before `speak`: adds 1-2 seconds of delay every time. During Talk, new speech arrives in the next message.
- The name "Conversation": long, and does not pair with Listen. "Speaking" is confusing with the indicator shown during audio playback.

## 11. Length of speech (2026-12-15)

**Decision**: Basically 2-3 sentences. When it would be longer, say the main point and then ask "May I continue?". Do not shorten by cutting content.

**Reason**: Listeners cannot keep up when spoken to at length all at once, but there are situations that need a detailed explanation.

## 12. Profiles (2026-12-15)

**Decision**: Allow behavior settings (which audio to listen to, when to send, Talk, voice output device, minutes, etc.) to be saved under a name and switched freely. Provide meeting and one-on-one development as defaults. Devices are not part of a profile and are shared globally.

**Reason**: Meetings and development need different behavior, and there are many cases in between. Devices are machine-specific, so keeping them per profile would be hard to manage.

## 13. Volvex owns the microphone path (2026-12-15)

**Decision**: Volvex captures the microphone, mixes it with the AI's voice, and keeps outputting to the virtual microphone. Settings shows the audio path as a diagram with a level meter at each point.

**Reason**: Windows' "Listen to this device" is a per-microphone setting that is hard to understand, and the path was confusing every time. The same setup works on macOS.

**Cost**: While Volvex is not running, the meeting app's microphone is silent. Latency is expected to grow by tens of ms. Drift between separate clocks has to be compensated.

## 14. Key bindings (2026-12-15)

**Decision**: Use only in-window shortcuts, configurable in settings. Defaults are Talk now = Mod+Enter, Stop speaking = Mod+. (Mod is Ctrl on Windows, Cmd on macOS).

**Reason**: Mod+Enter is common for sending, and the agent's TUI uses Shift+Enter for newlines, so taking it costs nothing. Esc is used to interrupt the agent. Ctrl+Space is sometimes used to switch the IME.

**Rejected alternatives**: Global hotkeys (not needed now; macOS requires the accessibility permission).

## 15. Wait for a pause in speech before sending (2026-12-15)

**Decision**: For every trigger (keyword / during Talk / periodic sending), do not send until human speech has paused for `pause_seconds` (default 1.5 seconds). Whether speech has paused is judged from the listener's state (no source is mid-speech and nothing is waiting for transcription). The threshold is configured independently of the triggers. Send and the minutes request do not wait.

**Reason**: During Talk, each sentence was sent separately, and every time the agent replied "I'll stay quiet", which was wasteful. Bundling one continuous remark into one message reduces the number of replies.

**Rejected alternatives**: Send M seconds after the last utterance is transcribed (simple to implement, but sends while a long utterance is still being transcribed). An independent "M seconds of silence" trigger (simpler as a condition on all sending). A cap on the wait when the conversation continues (only delays periodic sending, so not needed now).

## 16. Turn Talk now into Send now and drop ask (2026-12-15)

**Decision**: Rename Talk now to Send now and place the button at the bottom of the transcript (no shortcut label shown). Send now enters Talk and sends the unsent speech as `talk` without waiting. `ask`, which requested "answer right now", is removed. The setting key is `[keys] send`.

**Reason**: Whether to answer can be left to the agent's judgment, and when an answer is required the user can type in the terminal. A send button feels more natural next to the transcript being read.

## 17. Keywords are one global list (2026-12-15)

**Decision**: Drop per-agent `aliases` in favor of a `[behavior] keywords` list. Defaults are AI, Claude / クロード, Codex / コーデックス, ChatGPT / チャットGPT. Editable from Settings. Alphanumeric keywords match on word boundaries.

**Reason**: In meetings, people call it "AI" or by a name they know, regardless of which agent is in use. One mechanism is simpler and can be fixed from the screen. Without word boundaries, `AI` matches things like `said`.

**Cost**: Messages are sent even when the word merely comes up as a topic, as in "about introducing AI". The agent stays quiet unless asked, so the only effect is more sends.

## 18. Rename talk_window to listen_after (2026-12-15)

**Decision**: Rename `[behavior] talk_window` to `listen_after`, and in Settings place it under Talk (Auto: back to Listen after) rather than the send triggers.

**Reason**: This value is not a send trigger but the time until Auto returns to Listen.

## 19. Two-level settings screen (2026-12-15)

**Decision**: Settings shows top-level sections on the left (Audio / Trigger / Talk / Shortcuts) and the selected section on the right, with only the right side scrolling. Talk's mode and voice settings are grouped under Talk. Item labels are short, and descriptions appear on hover over the label (a custom popup that appears instantly, not the browser's standard `title`). Keywords and shortcuts are lists with one per line.

**Reason**: As items grew they no longer fit on one screen, and the top and bottom were cut off in short windows. Long labels and descriptions filled the screen. A list keeps its shape as items are added.

**Rejected alternatives**: The `title` attribute (takes about 1 second to appear and cannot be styled to match). Comma-separated keyword input (hard to read when long, and words cannot be removed one at a time).

## 20. Lighten the top of the screen (2026-12-15)

**Decision**: The top bar holds only app-wide items (connection state, Settings). Talk's mode (Off / Auto / Always) moves to Talk in Settings. The meeting and agent state (agent, delivery method, Listen / Talk, pending send), Speaking – stop and End meeting are grouped at the top of the center panel. Pause / resume listening goes above the transcript, Follow latest goes on the bottom row with Send now, and nothing is placed on the heading row. Follow latest turns OFF when scrolling up and jumps to the bottom when turned ON (the state is not saved).

**Reason**: The mode is not changed often during a meeting. The meeting's state and actions are easier to understand next to the meeting's heading. The listening controls concern the transcript, so they sit beside it. Scrolling up to read past remarks should not be pulled back to the latest.

**Rejected alternatives**: Put End meeting on the meeting item in the sidebar (hard to find), put it next to Send now (an ending action next to a frequently pressed button).

## 21. UI hot reload (`volvex app --dev`) (2026-12-15)

**Decision**: With `--dev`, Python starts the Vite dev server and the window opens it. Vite proxies `/ws` to the Python server. The Python side does not hot reload.

**Reason**: We want to check UI changes without restarting the app. It takes one command, and React state is preserved. The Python side holds the agent's PTY, listening and the transcription model, and restarting it ends the meeting.

**Rejected alternatives**: Start Vite and `volvex app --port` separately (two launches every time, and a fixed port). `vite build --watch` with manual reload (screen state is lost). Automatic Python restart (the agent in the meeting exits).

## 22. How the audio router is built (2026-12-15)

**Decision**: Build `AudioRouter` as the implementation of 13. Keep it running for the whole time the app is running, holding a 48 kHz stream open on a thread in the same process. Absorb clock drift by keeping the microphone buffer around 40 ms (drop when it overflows, refill with silence when it runs dry). Allow switching whether the microphone is sent to the meeting with `[voice] mic_to_meeting`.

**Reason**: It is more natural for the meeting app's microphone to stay alive outside meetings too. A thread keeps the exchange with speech synthesis simple, and dropouts can be verified by counting them. Correction by slight resampling will be added if dropping and filling is not enough. The mute toggle also lays the groundwork for a later push-to-talk.

**Rejected alternatives**: A separate process from the start (passing audio becomes complex; move it if dropouts become noticeable), run only during meetings (the meeting app's microphone would be silent outside meetings), share the same microphone stream as transcription (ties the router's lifetime to starting and stopping listening).

## 23. Make the audio settings a path diagram (2026-12-15)

**Decision**: Turn Audio in Settings into an audio path diagram, with devices selected on the diagram's nodes (Meeting audio, Microphone, Virtual mic, Monitor). Each node gets a level meter, line colors show whether audio is flowing, stopped or failing, and easily confused devices get a warning. The Settings sections become Audio / Transcript / Behavior / Talk / Shortcuts (Transcript is language, transcription style and utterance segmentation; Behavior is send triggers and Back to Listen after; Talk is the voice). Talk's mode goes back to the top bar. The "meeting" buttons are called New session / End session.

**Reason**: Device settings were split between Audio and Talk, and it was impossible to tell which sound went where. Choosing on the path shows the selected device's role and the result (meter, warnings) in the same place. Talk's mode is switched during meetings, so it belongs in an always-visible place rather than deep in Settings. Back to Listen after, like the send triggers, is a setting for behavior during a meeting.

**Rejected alternatives**: Keep the diagram display-only with separate selection fields as before (the same device appears in two places), push meter values continuously (keeps flowing over the WebSocket even when Settings is not open), use a graph drawing library (overkill for a fixed diagram of 6 nodes).

## 24. Pass the Talk mode policy in the startup instructions and show only the state each turn (2026-12-15)

**Decision**: The agent has two states, Listen and Talk, and the UI's Talk mode (Off / Auto / Always) decides which one it is in (Off is always Listen, Auto switches automatically, Always is always Talk). The Talk policy differs by mode: Talk under Auto stays quiet when in doubt, Always speaks when in doubt (it stays quiet for backchannels or noise only, or when clearly addressed to someone else). The policy is passed once in the startup instructions, and each message contains only the state (with a few words of policy) and the reason it was sent. The UI label changes from Talk to Talk mode.

**Reason**: The same request text (stay quiet when in doubt) was sent for Talk under both Auto and Always, so the agent tended to stay quiet even in Always, and which mode it was in was not conveyed. The policy does not change during a meeting, so it goes in the instructions and keeps each message short. The mode can change during a meeting, so the state is shown every time. Always is not limited to one-on-one use.

**Rejected alternatives**: Send the full policy every turn (long, and duplicates the instructions), send only the mode name (leaves the agent to infer behavior from the name), in Always, always answer only my own (`me`) remarks (Always is a setting that does not care who is speaking).

## 25. Python 3.14 and dependency updates (2026-12-15)

**Decision**: Move to Python 3.14 (`requires-python = ">=3.14"`, `.python-version`) and raise the lower bounds of direct dependencies to the latest versions at that time. transformers released 5.27.1, which includes Cohere Transcribe 2 (`cohere_asr`), so stop pinning a main commit and switch to the release.

**Reason**: We are in active development and do not need backward compatibility, so staying on the latest Python and dependencies keeps later updates small. Confirmed that all dependencies install on 3.14 (including pythonnet 3.2 for pywebview's Windows backend, torch 2.15, and VOICEVOX CORE's abi3 wheel), and that tests, VAD and transcription work. Switching to the release removes the reason for the commit pin (unreleased features).

**Rejected alternatives**: Stay on 3.13 (no dependency failed on 3.14), keep the transformers commit pin (unnecessary now that it is in a release).

## 26. Split the path diagram into IN / OUT and play the monitor on the meeting speaker (2026-12-15)

**Decision**: Make the path diagram in Settings' Audio three columns: sound coming into Volvex (IN), inside Volvex, and sound Volvex sends out (OUT), and name the nodes after voices (Others' voice / Your voice / Agent voice, To the meeting / To you). The monitor becomes Agent voice's To you toggle, and its destination is Others' voice's speaker (`[audio] speaker`). `[voice] monitor_device` is removed.

**Reason**: Inputs and outputs looked mixed, and device names like Meeting audio or Microphone did not tell what sound they carried. The speaker for hearing the meeting and the speaker for hearing the AI's voice are the same, so a separate setting is not needed. The problem of the AI's voice entering the loopback of the same speaker is prevented by the existing mechanism that silences the loopback during playback.

**Rejected alternatives**: Call Microphone "Your mic" (naming all three sources after voices makes the flow readable), keep the monitor's output device separately selectable (there is no situation to use different ones).

## 27. Limit the virtual microphone choices to virtual devices and remove microphone mute (2026-12-15)

**Decision**: Limit the devices selectable for To the meeting to virtual cable entry points (speakers whose name contains VB-Audio / CABLE / BlackHole), and guide which microphone to choose in the meeting app by replacing Input with Output in that device name. Remove the switch that stops sending the microphone to the meeting (`[voice] mic_to_meeting`, Send on the path diagram). To you becomes a switch on the line from Agent voice to To you.

**Reason**: Choosing a normal speaker means the voice never reaches the meeting, and a fixed hint (CABLE Output) would be wrong for other virtual cables. Mute only matters when "I stay quiet but let the AI speak", and it is an action pressed instantly during a meeting, so it goes unused in Settings (YAGNI). A switch on the line lets the diagram itself show that the path is cut.

**Rejected alternatives**: Fix the virtual microphone and make it unselectable (cannot choose between CABLE-A / B and so on), move mute to the main screen (build it together with push-to-talk when needed).


## 28. Remove virtual cables from the input choices and drop the default speaker warning (2026-12-16)

**Decision**: Remove virtual cables (those used for To others) from the choices for Others' voice and Your voice. Remove the warning that Windows' default speaker is a virtual cable, and show a short warning only when Others' voice or Your voice actually resolves to a virtual device (when "Default" points to one).

**Reason**: Installing VB-CABLE often makes CABLE Input the Windows default, and the warning kept appearing even when Volvex's path was correct. Virtual cables are only for To others, so offering them on the input side is meaningless. Others' voice's speaker is also the destination of To you, so the warning when it points to a virtual cable is kept.

**Rejected alternatives**: Keep the default speaker warning (a false alarm unrelated to Volvex's path), remove Default from the choices when "Default" points to a virtual cable (the meaning of `""` would change with the situation, which is confusing).

The To others description also drops the hint built from the device name (CABLE Input → CABLE Output) in favor of the general sentence "choose the other end of the virtual cable as the meeting app's microphone". Virtual cable names differ by OS and product (macOS's BlackHole uses the same name for entry and exit), so replacing names can give wrong guidance.

## 29. Have the user choose the working directory every time, and keep transcripts on the Volvex side (2026-12-16)

**Decision**: New session chooses the **working directory** where the agent runs, not the record root. There is no default; recently used folders and folders trusted by Claude Code / Codex (excluding hidden folders and those under AppData) are offered as candidates, and anything else is chosen with an in-app folder browser. Transcripts go in `~/.volvex/sessions/<datetime>-<title>/`, and the agent reads them with `get_transcript` (paged by number). `[recording] root` is removed, and recently used folders move to `[sessions] recent`.

**Reason**: Volvex is used not only for meetings but also for one-on-one development, where the working directory is a repository. Creating record folders under a root clutters the repository, and starting in a default root makes the agent run in an unintended place. Keeping transcripts outside the working directory adds no permission prompts if the agent reads them over MCP. The OS folder picker dialog is not available with `--browser`, so the choice is made in the app.

**Rejected alternatives**: Put records in `.volvex/` inside the working directory and hide them with `.gitignore` (some repositories want them in git, and Volvex would be fixing the placement decision), keep the current approach of putting records directly under the root (pollutes repositories), the OS folder picker dialog (not available with `--browser`).

## 30. At the end, the agent and user decide on a "wrap-up" instead of minutes (2026-12-16)

**Decision**: End session goes through a confirmation dialog and then asks the agent for a wrap-up. The agent judges from the session's content what record to keep (minutes, a work log, or none) and proposes its location, name and content following the working directory's rules (CLAUDE.md, AGENTS.md, skills, existing record folders and naming). The user approves or amends in the terminal, and once the agent has written it, it notifies Volvex with MCP's `finish_session(files)`, and Volvex exits the agent and closes the session. `[minutes]` is replaced by `[wrap_up]`, and the hard-coded `minutes.md` is dropped.

**Reason**: The kind of record and where to put it differ per repository (minutes in a minutes folder as `{yyyyMMddHHmmss}_{theme}.md`, a work log in `devlog/`, etc.). Whether it goes in git is also decided by those rules, so rather than Volvex deciding uniformly, it fits better to let the agent, which can read the rules, propose and the user approve. Because the agent signals the end explicitly instead of Volvex guessing from the presence of files, the session does not close midway no matter how many rounds of proposals and amendments there are.

**Rejected alternatives**: The current approach of having it write `minutes.md` into the record folder (does not fit development work logs, and ignores the repository's rules), also having it propose every time whether to commit to git or ignore (the rules decide it, and the user instructs if needed), keep the agent running after the wrap-up (unnecessary if the End flow includes reaching agreement on the wrap-up).

## 31. Rename meeting to session in the code (2026-12-17)

**Decision**: Align the code's names with session, as on screen and in the docs. `meeting.py` → `sessions.py` (`SessionManager`, `Session`), `MeetingLog` → `SessionLog`, the UI and protocol's `start_meeting` / `end_meeting` / `meeting` events and so on to `session`, and the UI's `meeting-list.tsx` / `new-meeting-dialog.tsx` to `session-list.tsx` / `new-session-dialog.tsx`. Words that refer to the meeting app or meeting audio (meeting app, etc.) stay as they are. The level of the other party's voice while listening is called `others`.

**Reason**: Volvex is used for both meetings and one-on-one work, so leaving only the code as meeting makes it hard to map to the docs. The module is not named `session.py` because it would collide with the `session/` package that handles the agent's process.

**Rejected alternatives**: Change only the on-screen wording and keep the code (the docs would have to keep explaining the name mapping).

## 32. Show the dropout warning only when dropouts increased in the last 10 seconds (2026-12-17)

**Decision**: The dropout warning in Settings → Audio is shown not from the cumulative count since the path was opened, but only when the count added in the last 10 seconds (the sum of underruns and drops) is 1 or more. The counting is done in the UI, taking the difference of the cumulative counts received every 0.1 seconds.

**Reason**: On the real machine the cumulative count was gaps 25 / skips 38, but it did not grow while Settings was open. Dropouts at startup or right after switching devices stayed in the cumulative count, warning about a problem that was no longer happening.

**Rejected alternatives**: Widen the microphone buffer beyond 40 ms (consider it, at the cost of latency, after confirming whether dropouts are actually audible), keep a time window in the core (it is a display concern, so the UI is enough).

## 33. No profiles (2026-12-17)

**Decision**: Do not build profiles that save named settings for meetings and development and switch between them.

**Reason**: The only thing we actually want to change between uses is Talk mode, which can be switched instantly on the main screen. Send triggers and wait times are rarely changed once set (YAGNI). Reconsider if frequently changing settings becomes a nuisance.

**Rejected alternatives**: Save a full set of settings under a name and switch between them (right now Talk mode is the only thing to switch).

## 34. Allow resuming a closed session (2026-12-17)

**Decision**: Put Resume in the center panel of a closed session to reopen the same session. Record the agent's conversation ID in the record folder's `session.json`; Claude is passed the ID with `--session-id` at launch and resumed with `--resume`, and Codex is resumed with `resume` after finding a marker included in the instructions in its conversation record (rollout). `session.json` is loaded at startup, so sessions stay in the list after a restart. "Remove from list", which removed a session from the list, is replaced by Archive, which tucks it away without deleting it (restorable with Unarchive from the collapsible Archived section).

**Reason**: We want to resume development from the continuation of the same conversation, and to look back at a meeting's content later. The transcript body has no agent conversation ID, so Volvex has to record it at launch. The ID is handled through arguments appended to the agent's launch command, so even a wrapper command that passes its arguments through can resume without any wrapper-specific handling. Keeping past sessions listed makes the list long, so they can be tucked away instead of deleted.

**Rejected alternatives**: Start as a new session holding only a link to the previous one (the records split and it is not a continuation of the same work), allow Resume only for sessions closed while the app is running (lost on restart, so unusable for resuming the next day or looking back later), put "Open a past session" in New session (we want to resume directly from the closed session's screen), use `resume --last` in Codex (picks up a conversation used separately in the same folder), look up the ID from the wrapper command's records (Volvex would depend on the wrapper).

## 35. End the session by voice and conduct the wrap-up by voice too (2026-12-17)

**Decision**: Add `end_session` to MCP; when the user asks by voice, the agent calls it to end the session and enter the wrap-up (it returns the wrap-up instructions as its result). During the wrap-up, including when ended with the button, listening continues, the user's (`me`) speech is delivered as `wrapping`, and `speak` is allowed. Listening stops when the session closes. End without wrap-up stops listening and then closes, as before.

**Reason**: When working one-on-one by voice, we want to finish by voice too. Making only the ending voice-driven would still require typing the wrap-up approval in the terminal, so listening and speaking continue during the wrap-up. The risk of ending by mistake is limited by restricting it in the tool description and instructions to "only when the user clearly asks to end this session", by the wrap-up proposal and approval in between, and by the ability to come back with Resume after closing.

**Rejected alternatives**: Make the tool the same as the button and do the wrap-up in the terminal (not completable by voice alone), also provide a tool that ends without wrap-up (if no record is needed, answering "none" in the wrap-up is enough), also deliver `others` speech during the wrap-up (voices heard after a meeting are not the wrap-up's counterpart), show a confirmation dialog when ending by voice (not completable by voice alone; Resume can bring it back).

## 36. Stop input in closed sessions, and hide listening and voice controls on screens that are not live (2026-12-17)

**Decision**: A closed session's terminal does not accept input (`disableStdin`) and is slightly dimmed. Pause / resume listening and ■ Speaking – stop are shown only while displaying the live session (including during the wrap-up). Only one session runs at a time, as before.

**Reason**: The agent's last screen remained in a closed session's terminal, looking as if it accepted input while input was actually discarded. When viewing a closed session, the listening controls looked as if they belonged to that session.

**Rejected alternatives**: Overlay an "Ended" band and Resume on the terminal (the Resume in the header and the state display are enough), run several sessions at once and switch which one holds listening (one is enough now), pressing from a closed session closes and takes over the live session (risk of closing it unintentionally).

## 37. Send the transcript when a session is opened (2026-12-17)

**Decision**: Remove the transcript from the `snapshot` sent when the UI connects, and send it with `load_transcript` the first time a session is displayed. The UI discards `utterance` for sessions not yet loaded and receives them all at once when opened.

**Reason**: Now that past sessions are listed after a restart, sending every session's transcript (up to 2000 utterances each) on every connection makes startup and reconnection heavier as sessions accumulate.

**Rejected alternatives**: Include only the live session's transcript in `snapshot` (one mechanism of loading on open is enough), have the Python side also not read transcripts until opened (with the current volume, loading at startup is not a problem).

## 38. `volvex install` bundles the build, the voice and the Start menu (2026-12-17)

**Decision**: `uv run volvex install` builds the UI, downloads VOICEVOX (only if missing), and creates the "Volvex" Start menu entry, in that order. The shortcut points to `volvex-app` in this checkout's environment (`[project.gui-scripts]`, opens no console), and output is written to `~/.volvex/app.log`. `volvex voice-setup` is absorbed into `install` and removed.

**Reason**: Instead of typing `uv run volvex app` every time, we want the same experience as opening from the Start menu after `make install`. Voice setup is also a one-time preparation, so it goes into the same command. The VOICEVOX downloader asks for agreement to its terms of use in the terminal, so doing it from a command is natural.

**Rejected alternatives**: Make `volvex` usable from anywhere with `uv tool install` (reinstalls torch and the rest into another environment, and launching is still a command), bundle into an exe (large dependencies, rebuilt on every update), prompt for VOICEVOX setup with a popup when the app opens and run the downloader in an in-app terminal (deferred for now; `install` is enough), put a button in Settings to create the shortcut (a one-time task, so a command is enough).

## 39. The app icon is a V drawn with a spectrum analyzer (2026-12-17)

**Decision**: The icon is a V drawn with 5 spectrum analyzer bars on a dark rounded-square background. The bars are a pale green made of stacked blocks (`#9ccf9f`), with only the peak hold at the tip in the UI's amber accent (`#e0a458`). The background extends to the edges, with a corner radius of 32. The source is `ui/public/favicon.svg` (the UI's favicon), and `ui/public/volvex.ico`, drawn from it at each size, is used for the Start menu shortcut and the window (`webview.start(icon=…)`). On Windows, the process's AppUserModelID is set to `Volvex` so that the taskbar shows Volvex's button and icon rather than Python's launcher.

**Reason**: It is an app that listens to and speaks with voices, so we want V and audio in one shape. Connecting the amber tips forms the V, and the bar count was cut to 5 with larger blocks so the shape survives at small sizes. A strong green buries the amber V, so it was made pale.

**Rejected alternatives**: A green diamond resembling Vim or a heavy serif V, a V with a sound wave (the wave collapses at 16px), a two-color V (no link to voice), a speech-bubble V (commonplace), 7-9 bars (too fine at small sizes).

## 40. Make the icon background transparent and the blocks larger (2026-12-17)

**Decision**: Remove the dark rounded-square background from the icon in 39, making it transparent, and extend the blocks to 32px inside each edge (each about 77 × 62). The UI's green (toggles, LIVE badge, notification line, `me`, level meters) is aligned with the icon's green `--green: #9ccf9f`.

**Reason**: The background makes the bars smaller by its margin, and its square stands out in the Start menu and taskbar. Without it the bars can be as large as possible in the same size, and the V reads on both light and dark backgrounds. Different greens inside and outside the app lack cohesion.

**Rejected alternatives**: Keep the dark background (as in 39), fit the blocks 48px inside (too thin at small sizes).

## 41. Separate the icon colors from the UI and make them visible on light backgrounds (2026-12-17)

**Decision**: Set the icon's green to `#5aaf5f` and amber to `#f5a623`, not aligned with the UI colors. The UI palette is the gray backgrounds (`--bg #0f1114`, `--panel #171a1f`, `--panel-2 #1e2229`, `--selected #2d3646`, `--border #2a2f38`), text (`#d8dde6` / `#8a93a3`), the yellow accent `#f5c451`, green `#7bc47f`, blue `#7ab8ff`, red `#ff6b6b`, the Claude / Codex badges (`#d97757` / `#7896fa`), and the terminal (`#14161a`). Speaker colors are green for `me`, blue for `others`, and the yellow accent for `ai`. The blue was made lighter than the referenced palette's `#5fa8ff` so that, as a speaker color, it looks as bright as the green.

**Reason**: The icon has a transparent background, so it is placed on both light backgrounds (Start menu and taskbar in the light theme) and dark ones. With the UI's pale colors, the contrast ratio against a light background is only 1.6-2.0, which is hard to see. But darkening the UI by the same amount makes the dark-theme UI dull and too heavy. The icon's green is a middle brightness visible on both backgrounds (about 2.5 on light, about 6.3 on dark), and the amber was made slightly brighter so the V at the tips looks vivid (about 1.8 on light, about 9.3 on dark).

**Rejected alternatives**: Keep the icon and UI in the same colors and darken both (the UI becomes too heavy), darken until reaching WCAG's 3:1 (dull in both the UI and the icon), keep the current colors and add a dark outline (heavy on light backgrounds, and the shape breaks down at 16px).

## 42. Write the docs in English (2026-12-17)

**Decision**: Write `docs/` (design.md, features.md, decisions.md) in English, like README.md, AGENTS.md and the code comments. The existing docs, including every past entry of this log, were translated once; their content is unchanged.

**Reason**: One language across the repository, and the docs are read by people and agents who do not read Japanese.

**Rejected alternatives**: Keep the past entries of this log in Japanese and write only new ones in English (the log would mix two languages), keep `docs/` in Japanese (the repository stays split by language).

## 43. Capture the meeting audio on macOS with a Core Audio process tap (2026-12-17)

**Decision**: On macOS, "others" is captured with a Core Audio process tap on the chosen speaker, run by a Swift helper that Volvex builds on first use. Windows keeps WASAPI loopback. Both sit behind `loopback_source`, so the speaker setting means the same on both.

**Reason**: Decision 2 assumed `soundcard`'s loopback, which macOS does not have (checked on a Mac: no loopback devices). The tap works like Windows loopback and needs no driver and no audio setup by the user, only one permission prompt.

**Rejected alternatives**: BlackHole with a Multi-Output Device (a second virtual cable, Audio MIDI Setup by hand, and the volume keys stop working on a Multi-Output Device), ScreenCaptureKit (asks for the screen recording permission, which macOS keeps reminding about, to get audio only), calling Core Audio from Python with ctypes (the tap API is Objective-C and the IO callback is real-time, so a helper process is simpler).

## 44. Give the macOS icon a rounded-square background (2026-12-18)

**Decision**: On macOS the app uses `ui/public/volvex-mac.png`, rendered from `ui/public/volvex-mac.svg`: the V of `favicon.svg` scaled by 1.25 on an 824 × 824 rounded square (corner radius 185) in a 1024 canvas, following Apple's icon grid. The background is `#2d3646`, the lightest of the UI's backgrounds (`--selected`). Windows keeps the transparent `volvex.ico` (decision 40).

**Reason**: macOS app icons are rounded squares; a transparent one looks out of place in the Dock, and macOS 26 shrinks icons without their own background onto a gray tile. The lightest UI background keeps the icon tied to the app while staying dark enough for the green and amber.

**Rejected alternatives**: The transparent icon on every OS (as in 40), the darkest UI background `--bg` (nearly black, the shape of the tile is lost on a dark Dock).

## 45. Add Volvex to ~/Applications on macOS with a shell-script bundle (2026-12-18)

**Decision**: On macOS, `volvex install` writes `~/Applications/Volvex.app`, the counterpart of the Start menu entry: an `Info.plist` (`com.volvex.app`, the microphone usage description), `Volvex.icns` made from `volvex-mac.png` with `sips` and `iconutil`, and a shell script that sets the `PATH` of the install run, changes to the home folder and `exec`s `.venv/bin/volvex-app`. The bundle is rewritten on every install.

**Reason**: Apps opened from Finder start with a minimal `PATH`, so `claude` / `codex` would not be found; the install runs in the user's own terminal, where they are. `exec` keeps the process that Launch Services registered for the bundle, so the Dock shows Volvex with its icon and macOS asks for the microphone on behalf of Volvex, not the terminal. Like the Start menu entry, it runs this checkout's code, so updates need no reinstall.

**Rejected alternatives**: Read the PATH from a login shell at every launch (`zsh -l` misses PATH set in `.zshrc`, and `-i` runs interactive setup), a py2app or PyInstaller bundle (a frozen copy that must be rebuilt after every change, and much larger), an Automator or AppleScript app (shows its own icon and name, and is harder to generate).

## 46. Leave the macOS microphone permission with Python (2026-12-18)

**Decision**: Correction to 45: after the launcher `exec`s Python, macOS grants the microphone permission to that Python (listed as `python3.14`, the pyenv build signed ad hoc as `python.exe`), not to Volvex; only the Dock name and icon come from the bundle. This is kept as is.

**Reason**: Volvex works the same either way. The costs are a less clear name in System Settings, the permission also covering other apps launched directly on the same Python, and a new prompt after that Python is replaced, all minor for a development checkout.

**Rejected alternatives**: Freeze Python into the bundle with py2app or PyInstaller (rebuilt after every change), a compiled launcher that keeps running and starts Python as its child (Python then shows its own Dock icon beside Volvex's).

## 47. Start a new conversation when the agent saved none, on resume (2026-12-18)

**Decision**: On resume, Volvex checks that the agent saved the session's conversation (Claude: `projects/*/<id>.jsonl` under `CLAUDE_CONFIG_DIR`; Codex: the rollout holding the session marker, as before). If not, the agent starts a new conversation and the session resumes as usual.

**Reason**: Agents save a conversation only once it has a message, so a session that ended before anything was sent to the agent could not be resumed: Claude exited with an unknown session ID while the session stayed live without an agent. There is nothing to continue in that case, and the transcript still continues in the same record folder.

**Rejected alternatives**: Refuse to resume such a session (the user wants to continue recording in it), detect Claude's error after it exits and relaunch (depends on its message text and shows the error first).

## 48. Load the transcription model from the local cache first (2026-12-18)

**Decision**: The model and its processor are loaded with `local_files_only=True` first; only if that fails (not cached yet) are they loaded online, which downloads them.

**Reason**: Online, `from_pretrained` asks the Hub about every file even for a cached, pinned revision. On a network where IPv6 does not route, connecting to huggingface.co waits about 21 s for each of its eight IPv6 addresses before IPv4, so listening started after about 3 minutes instead of 3 seconds. The revision is pinned, so the cache cannot be out of date.

**Rejected alternatives**: Set `HF_HUB_OFFLINE` for the whole process (the first download would fail), leave it to the network setup (other users' networks have the same problem).

## 49. Reopen a stale audio route when the device list is refreshed (2026-12-21)

**Decision**: When the device list is requested (Settings opens, Refresh devices), the audio route is reopened if one of its streams failed or the devices it would open differ from those of its last open. A route that could not be opened is retried only once those devices change.

**Reason**: After the microphone was unplugged, the route stayed broken until Volvex restarted, so the meeting no longer heard the user even after plugging it back in. A stream does not always fail: it may keep running on nothing while the default microphone moves to another device, so comparing the devices catches that case too. Not retrying the same failure keeps Settings from repeating its error popup, e.g. when no virtual cable is installed.

**Rejected alternatives**: Retry on a timer while the route is broken (one more thread for a rare event), reopen the route on every refresh (a short gap in what the meeting hears whenever Settings opens), restart listening on refresh too (Resume listening already does it, with its own notice).

## 50. Limit VOICEVOX's CPU threads and make the count a setting (2026-12-22)

**Decision**: Synthesize with 4 CPU threads by default (`[voice] threads`, 0 = all cores), selectable in Settings → Voice. A change rebuilds the synthesizer at once instead of after a restart.

**Reason**: The agent's voice crackled at the start of each reply and recovered gradually, on the virtual microphone and the monitor alike, together with `data discontinuity` warnings. The next sentences are synthesized while the first one plays, and VOICEVOX used every core for seconds (on a Core Ultra 7 265U, about as long as the speech itself), starving the audio threads. Four threads synthesized almost as fast as all cores (20.6 s against 18.8 s for the same text), and with them the crackle went away; choosing All again (what VOICEVOX used before) brought some of it back. The best count depends on the CPU, so it is a setting.

**Rejected alternatives**: Keep all cores (the crackle), fix the count without a setting (CPUs differ too much), raise the audio threads' priority with MMCSS (not needed once synthesis leaves cores free; kept in reserve).

## 51. Play the agent's voice to the monitor 200 ms after the virtual microphone (2026-12-22)

**Decision**: The monitor lags the virtual microphone by `[voice] monitor_delay` (default 200 ms, 0-1000, set in Settings → Voice and applied at once). The monitor stays on the meeting's speaker, as decided in 26.

**Reason**: With Teams on Windows playing on the same headphones as the monitor, the other participants heard the user but never the agent. Teams' echo canceller removes whatever that speaker outputs, and the agent's voice reached the speaker and the virtual microphone at the same instant, a perfect echo; with the meeting on another speaker, or the monitor off, the voice got through. An echo canceller can only remove sound that left the speaker before it reached the microphone, so delaying the monitor makes the voice on the virtual microphone look like the user's own speech: at 200 ms it got through without changing Teams' settings. The meeting still hears the agent without delay; only the user hears it later.

**Rejected alternatives**: Turn off echo cancellation in Teams' high fidelity music mode (works, but has to be set in Teams each time and only for Teams), a second virtual cable as the meeting's speaker with Volvex mixing it into the headphones (one more driver to install), a separate monitor device (the user wants the agent on the same headphones), play the monitor first (that is how a real echo arrives, so it is cancelled, and the meeting would hear the agent late).
