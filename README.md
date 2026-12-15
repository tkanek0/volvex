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
- Each meeting gets a record folder with a live transcript and, at the end, minutes written by
  the agent.
- The agent receives the transcript when a keyword such as its name is heard, periodically
  for context, or when you press **Send now**; triggered sends wait for a pause in the
  speech. You can also type to it in its terminal. It speaks through
  Volvex's MCP tool `speak`.

Status: works on Windows. macOS is not verified yet.

Details: [docs/features.md](docs/features.md) (every feature, command and setting),
[docs/design.md](docs/design.md) (architecture), [docs/decisions.md](docs/decisions.md)
(decisions and their reasons).

## Requirements

- [uv](https://docs.astral.sh/uv/) and Node.js (to build the UI)
- [Claude Code](https://code.claude.com/) or [Codex](https://github.com/openai/codex) CLI.
  Claude gets meeting updates through a development channel: on Team / Enterprise plans an
  admin must enable channels.
- For the agent's voice: [VB-CABLE](https://vb-audio.com/Cable/) (needs admin rights and a
  reboot)
- Headphones: with speakers, your microphone also picks up the meeting audio

## Setup

```sh
uv sync
cd ui && npm install && npm run build
```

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
4. `uv run volvex voice-setup` downloads VOICEVOX (~1.8 GB) after you accept its terms;
   `uv run volvex voice-test` checks it. Pick the voice in **Settings → Talk**; **Settings → Audio** shows the whole audio route
   with level meters and warns about wrong devices.

Using VOICEVOX voices requires a credit such as `VOICEVOX:四国めたん` (shown in **Settings**).

## Usage

```sh
uv run volvex app              # open the Volvex window
uv run volvex app --browser    # same UI in the default browser
uv run volvex app --dev        # development: the UI reloads as you edit ui/src
```

1. **New session**: title, record folder (root) and agent. Listening starts with the meeting
   and the agent starts in the center terminal. Answer the agent's own dialogs there (folder
   trust, updates, approvals, Claude's development channel prompt); Volvex never answers them.
2. During the meeting:
   - Say a keyword (e.g. "Claude" / "クロード" / "AI"; editable in Settings) to hand it
     everything said since its last update, once the speech pauses.
   - **Talk mode** (top bar) sets when it may talk: **Off** (it only listens and replies in its terminal),
     **Auto** (it talks after a keyword or Send now, until it has been quiet for a while; when unsure
     it stays silent) or **Always** (it answers every turn; when unsure it speaks).
     In Talk every utterance reaches it, so you can simply answer its questions.
   - **Send now** (below the transcript, Ctrl+Enter / ⌘+Enter) sends the latest utterances now;
     **Ctrl+.** stops its voice.
   - Type instructions straight into its terminal ("research prior cases on this"). It reads
     the latest transcript first and saves what it produces in the record folder.
3. **End session → End & write minutes**: the last utterances are transcribed, the agent
   writes `minutes.md` and exits.

Records go to `<root>/<YYYY-MM-DD-HHMM>-<title>/`. Settings are in **Settings** and in
`~/.volvex/config.toml`, which explains its keys; agents (launch command and names) are defined
there. A wrapper command that passes its arguments through to the agent works too.

Command line tools: `volvex devices`, `volvex listen` (transcribe to the console),
`volvex bench`, `volvex voice-setup`, `volvex voice-test` (see `uv run volvex --help`).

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
