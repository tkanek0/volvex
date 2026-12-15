# Volvex

Let an AI agent listen to and speak in any meeting through OS audio I/O.
See [CONCEPT.md](CONCEPT.md) for the concept and roadmap.

Current stage: **step 3 — the agent speaks** (Windows first).

- Meeting audio (speaker loopback) and your microphone are captured separately, split into
  utterances with Silero VAD, and transcribed locally with Cohere Transcribe 2 Nano on CPU.
- Each meeting gets a record folder with a live transcript and, at the end, minutes written
  by an agent (Claude Code / Codex) that runs in an embedded terminal.
- The agent receives the transcript when it is addressed by name ("Claude, what do you
  think?") or when you press **Ask agent (F8)**; you can also type to it in its terminal. It answers
  the meeting through Volvex's MCP tool `speak` (if allowed); Volvex reads it aloud with
  VOICEVOX into a virtual microphone that the meeting app uses.

## Setup

```sh
uv sync
cd ui && npm install && npm run build
```

The first time listening starts, the Nano model (~1 GB) is downloaded from Hugging Face.

## Usage

```sh
uv run volvex app              # open the Volvex window
uv run volvex app --browser    # same UI in the default browser
```

1. **New meeting**: title, record folder (root), agent, and whether it may speak.
   Listening starts with the meeting. The agent runs in the center terminal; answer its own
   dialogs (folder trust, updates, approvals) there. Volvex never answers them.
2. During the meeting:
   - Saying the agent's name (aliases, e.g. "Claude" / "クロード") sends it every utterance it
     has not seen yet, so it always has the whole meeting; long stretches are passed as a line
     range of `transcript.md`. Only when **Agent may speak** is on.
   - **F8** asks it to respond in the meeting now.
   - Type instructions straight into the agent's terminal ("research prior cases on this").
     The agent first reads the latest transcript, then answers there and saves files in the
     record folder. Volvex never types into the terminal while you are typing: it waits until
     the input box is empty and you have not typed for 3 seconds.
3. **End meeting… → End & write minutes**: listening stops, the last utterances are
   transcribed, the agent writes `minutes.md` and exits. **Finish now** stops waiting.

Records go to `<root>/<YYYY-MM-DD-HHMM>-<title>/` (`transcript.md`, `transcript.jsonl`,
`minutes.md`). The agent's working directory is the root, so it asks to trust a root only once.
**Settings** sets the meeting audio, your microphone, the language and the agent's voice. Changes are
saved and applied at once, also while listening (a device change restarts capture briefly).

### Agent voice (one-time setup)

The meeting app can use only one microphone, so it uses a virtual one that carries both your
voice and the agent's:

```mermaid
flowchart LR
  M[Your microphone] -- "Windows: Listen to this device" --> C["CABLE Input"]
  L[Volvex voice] --> C
  L -. monitor .-> H[Your headphones]
  C --> T["Meeting app microphone = CABLE Output"]
```

1. Install [VB-CABLE](https://vb-audio.com/Cable/) (needs admin rights and a reboot). Keep your
   headphones as the default output and your real microphone as the default input.
2. Sound control panel (`mmsys.cpl`) → Recording → your microphone → Properties → Listen →
   check "Listen to this device", playback through **CABLE Input**.
3. In the meeting app, select **CABLE Output** as the microphone.
4. `uv run volvex voice-setup` downloads VOICEVOX (~1.8 GB) after you accept its terms;
   `uv run volvex voice-test` checks it. Pick the voice in **Settings**.

Using VOICEVOX voices requires a credit such as `VOICEVOX:四国めたん` (shown in **Settings**).
While the agent speaks, meeting audio is not transcribed, so that its voice coming back
through your headphones is not taken for another participant. **■ Speaking – stop** cuts it off.

### Settings

Settings live in `~/.volvex/config.toml` (written with defaults on first run; override the
directory with `VOLVEX_HOME`):

```toml
[recording]
root = ""          # default record root; "" = ~/.volvex/sessions

[voice]
style_id = 2       # chosen in the app
output = ""        # virtual microphone; "" = CABLE Input / BlackHole
monitor = true     # also play on your headphones

[voice.readings]   # how words are read aloud
Claude = "クロード"

[minutes]
# instructions = "...{minutes_path}...{transcript_path}...{title}..."

[[agents]]
name = "Claude"
kind = "claude"             # claude | codex: decides which options Volvex appends
command = ["claude"]        # any command that passes its arguments to the agent
aliases = ["Claude", "クロード"]
```

Volvex appends its own options (MCP server, allowed tools, meeting instructions), so a
wrapper command that passes its arguments through to the agent works too.

### Command line tools

```sh
uv run volvex devices                       # list speakers / microphones (* = default)
uv run volvex voice-setup                   # download the agent's voice (VOICEVOX)
uv run volvex voice-test "こんにちは"        # speak with the configured voice
uv run volvex listen                        # transcribe to the console without the UI
uv run volvex listen --save-segments data/segments
uv run volvex bench data/segments/<run>     # measure CPU transcription speed
```

Use headphones: with speakers, your microphone also picks up the meeting audio.

Record folders, `logs/` and `data/` hold meeting content; the last two are git-ignored.

## Security notes

The local server binds to 127.0.0.1 only. The UI WebSocket can type into agent terminals, so
it requires a secret generated per run (in the window URL); each meeting's MCP endpoint
requires its own secret, kept in `~/.volvex/run/<id>/` and deleted when the meeting ends.
