# Design

Volvex is an app that sits between the PC's speaker output and microphone input. It lets an AI agent (Claude Code / Codex) hear the meeting audio, synthesizes the agent's speech, and sends it back to the meeting through a virtual microphone. It does not depend on any meeting tool's API (see decision 1 in decisions.md for the reason).

## Overall structure

```mermaid
flowchart LR
  subgraph PC
    SPK[Speaker<br/>loopback] --> L
    MIC[Microphone] --> L
    subgraph Volvex["volvex app (Python process)"]
      L[Listener<br/>capture→VAD→transcription] --> MM[Session manager]
      MM --> LOG[(transcript.md / .jsonl)]
      MM -->|channel / PTY injection| AG
      MCP[MCP server<br/>speak / get_transcript /<br/>end_session / finish_session] --> MM
      MM --> VO[Voice output<br/>VOICEVOX]
      VO --> RT[Audio router]
      SRV[HTTP / WebSocket server] <--> CORE[Core Volvex]
      CORE --- MM
      CORE --- L
    end
    AG[Agent TUI<br/>claude / codex] -->|HTTP| MCP
    MIC --> RT
    RT --> CABLE[Virtual microphone<br/>CABLE Input]
    RT -.monitor.-> HP[Headphones]
    UI[UI ui/<br/>pywebview] <--> SRV
  end
  CABLE --> APP[Meeting app microphone]
```

- **Core (`Volvex`, `core.py`)**: Brings together the settings, the listener, the session manager and voice output. It knows nothing about how the UI communicates: it reports changes as events through `emit` and receives operations as method calls.
- **Server (`server.py`)**: A Starlette app that listens on 127.0.0.1 only. It provides the WebSocket for the UI (`/ws`), the UI's static files, MCP for the agent (`/mcp/`), and the stream to the channel relay (`/channel`).
- **UI (`ui/`)**: React + xterm.js. `volvex app` opens it in a pywebview window (`--browser` opens the default browser). Normally the Python server serves the prebuilt `ui/dist`. With `--dev`, Python starts the Vite dev server as a child process and the window opens that instead. (It is started directly with node, not through npm. If `node` is a shim such as Volta, Vite becomes its child process, so on exit the whole process tree is stopped. Standard input is not passed: if given the terminal, Vite puts it into raw mode for its shortcuts, a forced kill cannot restore it, and the launching terminal stops echoing input.) Vite proxies `/ws` to the Python server given in `VOLVEX_BACKEND`, so only the UI hot-reloads while the meeting and the agent keep running. The Python side is not reloaded (the agent's PTY, listening and the model live in the process, and restarting it would end the meeting).
- When the UI connects, it receives the whole state (`snapshot`). The socket opens only once the UI has subscribed to its events, since a fast local server can answer before React has mounted. Session transcripts are not included; the UI fetches them with `load_transcript` the first time it shows a session (the last 2000 utterances). After that, only that session's utterances are appended through `utterance`. This avoids sending everything on every connection as past sessions accumulate.

## Listening: the listener (`pipeline.py`)

```mermaid
flowchart LR
  A[Speaker loopback<br/>label=others] --> VA[VAD]
  B[Microphone<br/>label=me] --> VB[VAD]
  VA --> Q[Utterance queue]
  VB --> Q
  Q --> W[Transcription worker<br/>1 thread] --> U[Utterance]
```

- Each capture source has its own thread, and "me" and "others" are distinguished by which input they come from (no speaker diarization).
- Silero VAD splits 16 kHz, 512-sample blocks into speech segments. The transcription model does not support streaming input, so each segment is transcribed separately.
- Transcription runs Cohere Transcribe 2 Nano on the CPU (`transcribe/cohere_local.py`). CPU inference does not get faster when parallelized, so there is a single worker. The model is loaded at a pinned revision (`NANO_REVISION`) so that upstream updates do not trigger a re-download at startup. It is loaded from the local cache first (`local_files_only`), and only a missing model is downloaded: online, `from_pretrained` asks the Hub about every file even when cached, and on a network where IPv6 does not route each connection waits for the timeouts of all of huggingface.co's IPv6 addresses first (about 3 minutes).
- "others" is what plays on the chosen speaker (`audio/capture.py` `loopback_source`). On Windows it is WASAPI loopback through `soundcard`. macOS has no loopback, so a Core Audio process tap (macOS 14.2+) captures that speaker instead (`audio/tap.py`, below).
- The agent's voice comes back from the headphones into the loopback, so while voice output is playing, the `others` audio is replaced with silence (`mute`).
- The model is loaded the first time listening starts, which can take a minute; meanwhile the state is `loading`. Pausing, or the session ending, during that time cancels the start: every start and stop bumps a counter (`_listen_gen`), and a start whose number is no longer the latest gives up once the model is loaded, so at most one listener runs. The model itself is loaded once (`_load_lock`).
- Setting changes are applied without stopping listening. Language and mode take effect from the next utterance; for devices and the silence length that ends a segment, only the capture is swapped (`replace_sources`).

### The process tap on macOS (`audio/tap.swift`, `audio/tap.py`)

- `soundcard` cannot open a process tap, so a small Swift helper (`volvex-tap <speaker name>`) does it and writes mono 16 kHz float32 to stdout; `ProcessTapSource` reads it in 512-sample blocks. It taps every process playing on that speaker (`CATapDescription(excludingProcesses: [], deviceUID:)`), through a private aggregate device whose clock is the speaker. The helper finds the speaker by name itself: right after a device comes or goes, the device ids Volvex sees can be stale for a while, while a newly started helper sees the current ones.
- The helper is built with `swiftc` and signed ad hoc on first use, and rebuilt when `tap.swift` or `tap.plist` is newer (it is not committed). It needs the Xcode command line tools.
- macOS asks for the "System Audio Recording" permission on behalf of the *responsible* app, which is whatever launched Volvex (a terminal, an IDE, Claude Code). Such an app may lack the usage description, and then the request is denied without a prompt. So the helper re-executes itself as its own responsible process (`responsibility_spawnattrs_setdisclaim`) and carries an embedded Info.plist with `NSAudioCaptureUsageDescription`; the permission then belongs to `volvex-tap`. A rebuild changes its signature, so macOS asks again.
- While macOS waits for the user's answer, starting the tap blocks and no audio arrives, so stopping the source also terminates the helper.
- The aggregate device does not auto-start with the tap (`TapAutoStartKey` false): with auto-start, audio only flows while something plays, so the last utterance before a silence would never end.

## Sessions: the session manager (`sessions.py`)

- The unit is the session. It is used both for meetings and for one-on-one work between the user and the agent. Only one runs at a time.
- Transcripts are appended per utterance to Volvex's record folder `~/.volvex/sessions/<YYYY-MM-DD-HHMM>-<title>/`, as `transcript.md` (human-readable) and `transcript.jsonl`. Nothing is created in the working directory.
- The agent starts in the **working directory** the user chooses: the repository for development, or the folder that holds the records for a meeting. There is no default, because the agent runs there and follows that place's rules; deciding it implicitly could make the agent work somewhere unintended. The candidates are recently used folders and folders trusted by Claude Code (`hasTrustDialogAccepted` in `~/.claude.json`) / Codex (`trust_level = "trusted"`) (`workdirs.py`).
- The record folder also holds `session.json`, which is read at startup to list the session as a closed session (folders without it are not listed). The list is not kept only in memory so that sessions can be resumed after a restart. Transcripts are read back from `transcript.jsonl`, and the file is opened and closed on every append (closed sessions do not keep files open).
- **Resume** reopens the same session (same record folder, continued numbering). To let the agent continue its own conversation, the conversation ID is saved in `session.json`.
  - Claude: at startup Volvex generates a UUID and passes it with `--session-id`; on resume it adds `--resume <id>` if `$CLAUDE_CONFIG_DIR/projects/*/<id>.jsonl` exists.
  - Codex: the ID cannot be specified at startup. The instructions include `Volvex session <id>`, and on resume Volvex searches `$CODEX_HOME/sessions/**/rollout-*.jsonl` (those updated after the start) for the record containing it, and adds `resume <id>` with the ID from its first line.
  - Both agents save a conversation only once it has a message. If it was not saved (`saved_conversation` finds nothing), the agent starts a new conversation instead, since resuming would fail with an unknown ID.
  - Both only append to the preset launch command, so resuming also works with a wrapper command that passes its arguments through. On resume a new MCP secret is issued, and the resume is announced with the send reason `resumed`.
- The agent reads the transcript with `get_transcript` (paginated by number). It never has to read files outside the working directory, so there is no permission prompt on each read.
- The launch command is the `command` of the agent preset (`[[agents]]`) in the settings, plus the MCP endpoint, the allowed tools and the meeting instructions added by Volvex (`extra_args` in `session/agents.py`). It also works with a wrapper command that passes its arguments through.
- At the end, Volvex asks for a **wrap-up**. What to keep (minutes, work logs, etc.) and where and under what name to put it differ per repository (a minutes folder or `devlog/` conventions, skill rules). So Volvex does not decide; it has the agent propose based on the session's content and the working directory's rules, and the user approves or corrects by voice or in the terminal. The wrap-up starts either from End & wrap up, or when the agent, asked by the user by voice, calls `end_session` (the wrap-up instructions are returned as the tool result). Listening continues during the wrap-up: the user's (`me`) utterances are delivered with the send reason `wrapping`, and `speak` is allowed, because if the session was ended by voice the user should be able to finish the wrap-up by voice too. `others` is not delivered (voices heard after the meeting are not part of the wrap-up). Listening stops when the session closes (`on_closed`). When the agent has finished writing and calls the MCP `finish_session`, Volvex terminates the agent once that reply is done and it is waiting for input, and closes the session. The wrap-up state is `wrap` (`wrapping` → `done`; `skipped` if not requested; `unfinished` if the agent exits before `finish_session` or on Finish now).

```mermaid
sequenceDiagram
  actor U as User
  participant V as Volvex
  participant A as Agent
  alt Button
    U->>V: End session → End & wrap up
    V->>A: Wrap-up request (wrap_up)
  else Voice
    U->>A: "Let's wrap this up"
    A->>V: end_session()
    V-->>A: Wrap-up instructions
  end
  A->>U: Proposes the records to keep (location, name, content)
  U->>A: Approve / correct (voice arrives as wrapping)
  A->>A: Writes the records
  A->>V: finish_session(files)
  V->>A: Terminates it once it is waiting for input
  V->>V: Stops listening
```

### When to send: timing and Talk

The send reasons (`RequestKind`) are listed below. Only one of each reason is queued for sending. When sending, the message consists of a line with the agent's state and a line with the reasons it was sent, followed by all unsent utterances (if long, the range of utterance numbers and the `start` for `get_transcript`).

| Reason | Trigger |
|---|---|
| `addressed` | An utterance containing a keyword (`[behavior] keywords`) (when `keyword` is ON) |
| `talk` | Every utterance during Talk, and Send now (button / shortcut; the reason line is "the user pressed Send now") |
| `periodic` | There are unsent utterances and `periodic_seconds` have passed since the last send (for awareness; do not speak) |
| `resumed` | Reopened with Resume (earlier utterances are treated as already sent) |
| `wrapping` | The user's utterances during the wrap-up (the state line is `Wrap-up`) |
| `wrap_up` | End of the session (the wrap-up request text is attached) |

- Keywords are matched case-insensitively as substrings. However, a keyword that starts (ends) with an alphanumeric character only matches when the character before (after) it is not alphanumeric. This keeps `AI` from matching `said` or `email`, while it still matches when directly followed by Japanese text, as in `AIの`.
- **Wait for a pause in speech**: even when triggered, nothing is sent until human speech has paused for `pause_seconds`. Sending every sentence makes the agent reply "staying silent" each time, which is wasteful, so one continuous stretch of speech is bundled into one message. The listener decides whether speech has paused (`Listener.quiet_since`): when no source's VAD is in speech and no segment is waiting for transcription, it returns the time the last utterance closed. An utterance closes after the VAD silence `min_silence`, so the time from finishing speaking to sending is about `min_silence + pause_seconds`. When listening is stopped, speech is always considered paused.
- Send and the wrap-up request are sent without waiting (with Send, the user decides when to send). Send enters Talk, queues `talk` and cancels the wait.
- While the conversation does not pause, periodic sends are delayed too. This is acceptable because periodic sends are for awareness.

```mermaid
stateDiagram-v2
  Listen --> Talk: keyword heard / Send
  Talk --> Talk: while the AI is speaking, extend the window
  Talk --> Listen: listen_after seconds after entering Talk or last speaking
```

- The agent has two states, Listen and Talk. The Talk mode (`[behavior] talk`) decides which one it is in: `off` is always Listen (`speak` is refused), `auto` follows the state transitions above, and `always` is always Talk.
- The behavior for each state is given once in the startup instructions (`_INSTRUCTIONS`), and each message starts with only the state and the reasons it was sent (the state is included every time because changing the mode can change it mid-meeting). The state line includes the policy in a few words, to keep the agent from drifting from the instructions:

| Talk mode | State | State line (policy) |
|---|---|---|
| Off | Listen | Do not speak. If asked for input, reply in text |
| Auto | Listen | Do not speak |
| Auto | Talk | Speak if sure you are being asked, or if it continues an exchange with you. When unsure, stay silent |
| Always | Talk | Answer every turn. Stay silent only for backchannels or noise, or when clearly addressed to someone else. When unsure, speak |

```text
[Volvex] Meeting update
State: Talk (Talk mode Auto): when unsure, stay silent.
Sent because: you are in Talk.
New utterances since your last update:
[10:02:11] others: Yes, please go on
```
- While the AI's voice is playing, the Talk deadline keeps being extended, so a reply to "May I continue?" also arrives without the name being said.

### How to deliver: channel and PTY injection

```mermaid
flowchart LR
  MM[Session manager] -->|channel connected| S["/channel stream<br/>NDJSON"]
  S --> B["volvex.channel<br/>stdio MCP server"] -->|notifications/claude/channel| C[Claude]
  MM -->|otherwise| P[PTY injection<br/>when idle and the input box is empty] --> A[Claude / Codex]
```

- **Channel (Claude)**: At startup Claude launches `volvex-channel` (`python -m volvex.channel`) as a stdio MCP server. It is loaded as a development channel with `--dangerously-load-development-channels=server:volvex-channel`, so a confirmation appears on every launch (the user answers it). Once MCP initialization is done, the relay connects to Volvex's `/channel?token=…` and passes each line it receives as `notifications/claude/channel` (`content` and `meta.kinds`). Volvex treats this connection as "channel connected" and from then on sends without checking whether the agent is idle. Anything that arrives while Claude is working is passed together on its next turn. Since the input box is not used, it does not collide with the user's typing and does not mix into the history as "user messages".
- **PTY injection (Codex, and when the channel is not connected)**: When the prompt line is visible, there is no `esc to interrupt` or dialog for 1.5 seconds, the user has not typed for 3 seconds, and the input box is empty, the text is bracket-pasted and Enter is pressed (`session/agent.py`). Nothing is ever typed into a dialog. Codex sometimes reads a long paste as fast typing and turns Enter into a newline, so if the text remains in the input box, Enter is resent every 1.5 seconds (up to 10 seconds).
- **Checking whether the input box is empty** (`session/agents.py`): The screen is reproduced with pyte. The input box spans from the last prompt line (for Claude, the one right below a horizontal rule) to a blank line (Codex) or a horizontal rule (Claude). Placeholders and suggestions are drawn dim or gray, so any other characters mean "has input". The dim attribute (SGR 2), which pyte discards, is preserved. For environments without color, Claude's `Try "…"` is also recognized by its text.

## Speaking: voice output (`voice/`)

- The agent speaks with the MCP `speak`. Only the text passed to `speak` is heard in the meeting; normal replies are visible only to the user.
- VOICEVOX CORE is used in-process. The synchronous API holds the GIL during synthesis and stalls capture, so the asyncio API runs on a dedicated event loop. Its thread count (`[voice] threads`) is limited, because the next sentence is synthesized while the current one plays and, on all cores, it starves the audio streams. The count is fixed when the synthesizer is created, so changing it rebuilds the synthesizer and reloads the voices in use under the engine's lock; synthesis waits meanwhile.
- Text is synthesized sentence by sentence, and the next sentence is synthesized while the current one plays. Synthesized audio is passed to the audio router; voice output does not open devices. Stopping clears the router's queue.

### Audio router (`audio/router.py`)

```mermaid
flowchart LR
  MIC[Microphone 48 kHz] --> MB[Mic buffer<br/>target 40 ms] --> MIX((+))
  TTS[AI voice<br/>converted to 48 kHz] --> VQ1[Voice queue] --> MIX --> CABLE[Virtual microphone]
  TTS --> VQ2[Voice queue] --> MON[Monitor]
```

- The meeting app's microphone is the virtual microphone (by default `CABLE Input` / `BlackHole` is auto-detected), so while the app is running the stream to the virtual microphone stays open, and the microphone and the AI voice are mixed and written every 10 ms. The AI voice is also played to the monitor (`[audio] speaker`, i.e. the headphones the meeting plays on) through a separate stream. To keep the AI voice from being transcribed as "others" through that speaker's loopback, the loopback is silenced while the AI voice plays (the other participants are not transcribed during that time either). Devices are not reopened for each sentence, so sentence starts are not clipped and no gaps appear.
- The monitor plays the AI voice `[voice] monitor_delay` (200 ms) later than the virtual microphone, through a delay line in its render loop, so the lag stays constant across pauses. Meeting apps such as Teams on Windows cancel, as echo, whatever the speaker they play on outputs; an echo canceller only removes sound that left the speaker before it reached the microphone, so the voice that reaches the virtual microphone first is kept. Speech counts as playing until the delayed tail has played, so the loopback stays silenced for it.
- The microphone and the virtual microphone run on separate clocks and drift slowly. Microphone audio is buffered and output starts once 40 ms has accumulated. Above 100 ms, old audio is dropped back to 40 ms; on underrun, silence is output while it refills. The number of drops and underruns is counted in `AudioRouter.stats`.
- The output thread writes in step with the device's playback progress (each stream's output buffer is 30 ms). On macOS the device's buffer size is shared with its other clients (the process tap, the meeting app), so Volvex keeps it and instead keeps 30 ms queued in `soundcard`'s player: its blocking `play` returns only once that queue is empty, which would pad every device buffer with silence. It runs as a thread in the same process; if transcription or synthesis load makes dropouts more frequent, move it to a separate process.
- The AI voice (24 kHz from VOICEVOX) is converted to 48 kHz by linear interpolation.
- The microphone is captured in a stream separate from transcription (WASAPI shared mode and Core Audio both allow opening the same microphone multiple times; on macOS the clients share one buffer size, so the transcription capture does not set its own). The router's state (whether it is open, the failure reason, the opened devices) is sent to the UI as the voice output state. A stream that fails is dropped from the route, so the voice keeps playing on the others and speech still ends (its queue would otherwise never drain); if it was the virtual microphone, the agent cannot speak until the route is reopened. The route is not retried on its own: when the device list is requested (Settings opens, Refresh devices), it is reopened if one of its streams failed or the devices it would open differ from those of the last open (`refresh_route`). After an unplug a stream may fail, or keep running on nothing while the default device moves to another one. A route that could not be opened is retried only once its devices change, so refreshing does not repeat the same error popup. This keeps one user-triggered recovery path instead of a retry timer.
- While Settings > Audio is open, it sends `get_levels` every 0.1 seconds, and the core returns the peaks since the previous call (the router's microphone, virtual microphone and monitor, and the listener's loopback while listening) and the dropout counts. It is not sent continuously so that nothing keeps flowing over the WebSocket when no one is looking. Routing warnings (mixed-up virtual devices) are assembled by the core when it returns the device list (`Volvex.devices`).

## Security

- The server listens on 127.0.0.1 only. The UI's WebSocket can type into the agent's terminal, so it requires a secret generated at each startup (`?t=` in the window URL).
- The MCP endpoint and the channel stream identify the calling meeting by a per-meeting secret (`?token=`). Files containing secrets are placed in `~/.volvex/run/<id>/` and deleted when the meeting ends.
