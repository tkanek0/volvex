# Volvex

Let an AI agent (Claude Code / Codex) listen to and speak in any meeting through your PC's
audio: it hears what the speakers play and talks through a virtual microphone. No meeting-tool
API is involved, so it works with Teams, Zoom, Google Meet, Slack huddles or anything else that
plays audio. Transcription runs locally, so meeting audio never leaves the PC.

```mermaid
flowchart LR
  APP[Meeting app] -- speakers --> V
  MIC[Your microphone] --> V
  subgraph V[Volvex]
    T[Transcribe locally] --> A[Agent in an embedded terminal]
    A -- speak --> S[Voice: VOICEVOX]
  end
  S --> C[Virtual microphone] --> APP
```

- Meeting audio (speaker loopback) and your microphone are captured separately ("others" /
  "me"), split into utterances with Silero VAD and transcribed with Cohere Transcribe 2 Nano
  on the CPU.
- Works for meetings and for working alone with the agent. The agent runs in the working
  directory you choose; at the end it proposes which records to keep (minutes, a work log, ...)
  following that directory's rules, and writes them once you agree.
- The agent receives the transcript when a keyword such as its name is heard, periodically
  for context, or when you press **Send now**; triggered sends wait for a pause in the
  speech. You can also type to it in its terminal. It speaks through
  Volvex's MCP tool `speak`.

Status: works on Windows and macOS (14.2+).

Details: [docs/features.md](docs/features.md) (every feature, command and setting),
[docs/design.md](docs/design.md) (architecture), [docs/decisions.md](docs/decisions.md)
(decisions and their reasons).

## Requirements

- [uv](https://docs.astral.sh/uv/) and Node.js (to build the UI)
- [Claude Code](https://code.claude.com/) or [Codex](https://github.com/openai/codex) CLI.
  Claude gets meeting updates through a development channel: on Team / Enterprise plans an
  admin must enable channels.
- For the agent's voice: [VB-CABLE](https://vb-audio.com/Cable/) (needs admin rights and a
  reboot), or [BlackHole](https://github.com/ExistentialAudio/BlackHole) on macOS
- On macOS: the Xcode command line tools (`xcode-select --install`), see [macOS](#macos)
- Headphones: with speakers, your microphone also picks up the meeting audio

## Setup

```sh
uv run volvex install
```

This builds the UI, downloads the agent's voice (VOICEVOX, ~1.8 GB, after you accept its terms
in the terminal) and adds **Volvex** to the Start menu (Windows) or `~/Applications` (macOS,
found in Launchpad and Spotlight), which opens the window without a console (log:
`~/.volvex/app.log`). Run it again after updating or moving this folder; close Volvex first,
since `uv` cannot replace its files while it runs.

The first time listening starts, the transcription model (~1 GB) is downloaded from
Hugging Face.

### Agent voice (one-time)

The meeting app can use only one microphone, so it uses a virtual one. While Volvex runs, it
mixes your microphone and the agent's voice into it:

```mermaid
flowchart LR
  M[Your microphone] --> V[Volvex]
  V --> C["CABLE Input"]
  V -. agent's voice .-> H[Your headphones]
  C --> T["Meeting app microphone = CABLE Output"]
```

1. Install VB-CABLE. Keep your headphones as the default output and your real microphone as the
   default input.
2. If you used Windows "Listen to this device" for this before, turn it off (Sound control panel
   `mmsys.cpl` → Recording → your microphone → Properties → Listen); otherwise the meeting hears
   you twice.
3. In the meeting app, select **CABLE Output** as the microphone. It is silent while Volvex is
   not running.
4. `uv run volvex voice-test` checks the voice that `volvex install` downloaded. Pick the voice in **Settings → Voice**; **Settings → Audio** shows the whole audio route
   with level meters and warns about wrong devices.

Using VOICEVOX voices requires a credit such as `VOICEVOX:四国めたん` (shown in **Settings**).

### macOS

The steps above, with these differences:

1. Install the Xcode command line tools (`xcode-select --install`): the first time listening
   starts, Volvex builds its small Swift helper **volvex-tap** with them.
2. Install BlackHole instead of VB-CABLE: `brew install blackhole-2ch`. If **BlackHole 2ch** does
   not show up as a device, run `sudo killall coreaudiod` (or restart).
3. Run `uv run volvex install` in a terminal where `claude` / `codex` work: the app keeps that
   terminal's `PATH`, since apps opened from Finder get a minimal one. Run it again after
   installing an agent CLI elsewhere.
4. Open **Volvex** from Launchpad. The first time listening starts, macOS asks twice: allow
   **volvex-tap** to record system audio (it hears the meeting through it) and the microphone.
   The microphone permission is listed under the Python that Volvex runs on (e.g.
   **python3.14**), not Volvex, and is asked again after that Python is replaced. To change them
   later: System Settings → Privacy & Security → Screen & System Audio Recording / Microphone.
   Started with `uv run volvex app`, the microphone permission is asked for the terminal
   instead.
5. In the meeting app, select **BlackHole 2ch** as the microphone (not its own virtual devices
   such as "Microsoft Teams Audio"), and as the speaker the same device as **Others' voice** in
   **Settings → Audio**.

## Usage

Open **Volvex** from the Start menu or Launchpad, or:

```sh
uv run volvex app              # open the Volvex window
uv run volvex app --browser    # same UI in the default browser
uv run volvex app --dev        # development: the UI reloads as you edit ui/src
```

1. **New session**: title, working directory and agent. There is no default folder: pick a
   recent one, one trusted in Claude Code or Codex, or browse to another. Listening starts with the session
   and the agent starts in the center terminal. Answer the agent's own dialogs there (folder
   trust, updates, approvals, Claude's development channel prompt); Volvex never answers them.
2. During the session:
   - Say a keyword (e.g. "Claude" / "クロード" / "AI"; editable in Settings) to hand it
     everything said since its last update, once the speech pauses.
   - **Talk mode** (top bar) sets when it may talk: **Off** (it only listens and replies in its terminal),
     **Auto** (it talks after a keyword or Send now, until it has been quiet for a while; when unsure
     it stays silent) or **Always** (it answers every turn; when unsure it speaks).
     In Talk every utterance reaches it, so you can simply answer its questions.
   - **Send now** (below the transcript, Ctrl+Enter / ⌘+Enter) sends the latest utterances now;
     **Ctrl+.** stops its voice.
   - Type instructions straight into its terminal ("research prior cases on this"). It reads
     the latest transcript first and saves what it produces where the folder's rules say.
3. **End session → End & wrap up** (or ask the agent by voice to end the session): the agent
   proposes which records to keep, where and under which names (following CLAUDE.md,
   AGENTS.md and existing record folders). Volvex keeps listening, so you can answer by voice or
   in its terminal. Once you agree it writes them and calls
   `finish_session`, and Volvex closes the session. **End without wrap-up** keeps only the
   transcript.
4. **Resume** an ended session (also after restarting Volvex) to continue it: the agent
   continues its own conversation and the transcript continues. **Archive** folds it away.

Volvex keeps the transcript in `~/.volvex/sessions/<YYYY-MM-DD-HHMM>-<title>/`. Settings are in **Settings** and in
`~/.volvex/config.toml`, which explains its keys; agents (launch command and names) are defined
there. A wrapper command that passes its arguments through to the agent works too.

Command line tools: `volvex devices`, `volvex listen` (transcribe to the console),
`volvex bench`, `volvex voice-test` (see `uv run volvex --help`).

## Before using it in a meeting

- Tell the participants that an AI assistant listens and may speak; the agent introduces
  itself as an AI the first time it speaks.
- Check your organization's rules for AI tools. Transcription is local, but the transcript is
  sent to the agent's model provider.

## Security

The local server binds to 127.0.0.1 only. The UI WebSocket can type into agent terminals, so it
requires a secret generated per run (in the window URL). Each meeting's MCP endpoint and
channel stream require their own secret, kept in `~/.volvex/run/<id>/` and deleted when the
meeting ends.

## License

Volvex is released under the [MIT License](LICENSE). The models, voices and drivers it uses keep
their own terms:

- [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano):
  Apache 2.0.
- [Silero VAD](https://github.com/snakers4/silero-vad): MIT.
- [VOICEVOX](https://voicevox.hiroshiba.jp/): the terms you accept in `volvex install`, plus each
  voice's own terms; using a voice requires its credit (see [Agent voice](#agent-voice-one-time)).
- [VB-CABLE](https://vb-audio.com/Cable/) and [BlackHole](https://github.com/ExistentialAudio/BlackHole):
  installed separately under their own licenses.
