"""``volvex`` command line interface."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from volvex.audio import SAMPLE_RATE
from volvex.transcribe import Transcriber


def _add_transcriber_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default=None, help="Hugging Face model id (default: Nano)")
    parser.add_argument("--language", default="ja", help="language code, or 'auto'")
    parser.add_argument("--mode", choices=["clean", "verbatim"], default="clean")
    parser.add_argument("--dtype", choices=["float32", "bfloat16"], default="float32")


def _make_transcriber(args: argparse.Namespace) -> Transcriber:
    import torch

    from volvex.transcribe.cohere_local import (
        NANO_MODEL_ID,
        NANO_REVISION,
        CohereLocalTranscriber,
    )

    print("Loading transcription model...", flush=True)
    began = time.time()
    transcriber = CohereLocalTranscriber(
        model_id=args.model or NANO_MODEL_ID,
        revision=None if args.model else NANO_REVISION,
        language=None if args.language == "auto" else args.language,
        mode=args.mode,
        dtype=getattr(torch, args.dtype),
    )
    print(f"Model loaded in {time.time() - began:.1f}s", flush=True)
    return transcriber


def _cmd_app(args: argparse.Namespace) -> int:
    from volvex.app import run_app

    mode = "browser" if args.browser else "headless" if args.headless else "window"
    return run_app(port=args.port, mode=mode, dev=args.dev)


def _cmd_devices(_: argparse.Namespace) -> int:
    from volvex.audio import list_devices

    for kind, names in list_devices().items():
        print(f"{kind}:")
        for name in names:
            print(f"  {name}")
    return 0


def _cmd_listen(args: argparse.Namespace) -> int:
    from volvex.audio import SoundcardSource, find_loopback, find_microphone
    from volvex.pipeline import Listener
    from volvex.transcript import TranscriptLog
    from volvex.vad import VadConfig

    sources = [SoundcardSource(find_loopback(args.speaker), label="others")]
    if not args.no_mic:
        sources.append(SoundcardSource(find_microphone(args.mic), label="me"))

    transcriber = _make_transcriber(args)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = None if args.no_log else Path(args.log_dir) / f"{stamp}.jsonl"
    segment_dir = Path(args.save_segments) / stamp if args.save_segments else None

    for source in sources:
        print(f"{source.label:<6} <- {source.device_name}")
    if log_path is not None:
        print(f"log    -> {log_path}")
    print("Listening. Press Ctrl+C to stop.", flush=True)

    with TranscriptLog(log_path) as log:
        listener = Listener(
            transcriber,
            on_utterance=log.append,
            vad_config=VadConfig(min_silence_s=args.min_silence),
            segment_dir=segment_dir,
        )
        listener.start(sources)
        try:
            # Short joins keep the main thread responsive to Ctrl+C on Windows.
            while listener.running:
                listener.join(timeout=0.2)
        except KeyboardInterrupt:
            print("\nStopping: finishing pending utterances (Ctrl+C again to abort)...", flush=True)
            listener.stop(drain=True)
            try:
                while listener.running:
                    listener.join(timeout=0.2)
            except KeyboardInterrupt:
                listener.stop(drain=False)
                listener.join()
                print("Aborted; pending utterances were not transcribed.", flush=True)
    return 0


def _cmd_bench(args: argparse.Namespace) -> int:
    from volvex.wavio import read_wav

    paths: list[Path] = []
    for raw in args.paths:
        path = Path(raw)
        paths.extend(sorted(path.glob("*.wav")) if path.is_dir() else [path])
    if not paths:
        print("No WAV files found.", file=sys.stderr)
        return 1

    clips = [(p, read_wav(p)) for p in paths]
    transcriber = _make_transcriber(args)
    transcriber.transcribe(clips[0][1])  # extra warm-up on real speech, excluded from timing

    total_audio = total_compute = 0.0
    for path, audio in clips:
        duration = len(audio) / SAMPLE_RATE
        began = time.perf_counter()
        text = transcriber.transcribe(audio)
        elapsed = time.perf_counter() - began
        total_audio += duration
        total_compute += elapsed
        print(
            f"{path.name}: {duration:5.1f}s audio, {elapsed:5.2f}s ({elapsed / duration:.2f}x) {text}"
        )
    print(
        f"\n{len(clips)} clips, {total_audio:.1f}s audio, {total_compute:.1f}s compute, "
        f"RTF {total_compute / total_audio:.2f} (lower is faster; <1 is faster than real time)"
    )
    return 0


def _cmd_voice_setup(_: argparse.Namespace) -> int:
    from volvex.config import load_config
    from volvex.voice import is_installed, run_setup

    home = load_config().voice.home
    print(f"Installing VOICEVOX into {home}")
    code = run_setup(home)
    if code == 0 and is_installed(home):
        print('Done. Credit the voice when you use it, e.g. "VOICEVOX:四国めたん".')
    return code


def _cmd_voice_test(args: argparse.Namespace) -> int:
    import soundcard as sc

    from volvex.config import load_config
    from volvex.voice import VoicevoxEngine

    voice = load_config().voice
    engine = VoicevoxEngine(voice.home)
    style = engine.style(voice.style_id)
    print(f"Voice: {style.label} (credit: VOICEVOX:{style.character})")
    samples, rate = engine.synthesize(args.text, voice.style_id, voice.speed)
    sc.default_speaker().play(samples, samplerate=rate)
    return 0


def main() -> None:
    """Entry point of the ``volvex`` command."""
    # Device names may contain characters the console code page (e.g. cp932) cannot encode.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(
        prog="volvex", description="Volvex: bring an AI into any meeting"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    app = sub.add_parser("app", help="open the Volvex window (sessions, transcript, settings)")
    app.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free)")
    view = app.add_mutually_exclusive_group()
    view.add_argument("--browser", action="store_true", help="use the default browser")
    view.add_argument("--headless", action="store_true", help="only print the URL")
    app.add_argument("--dev", action="store_true", help="serve the UI with hot reload (Vite)")
    app.set_defaults(func=_cmd_app)

    devices = sub.add_parser("devices", help="list speakers and microphones")
    devices.set_defaults(func=_cmd_devices)

    listen = sub.add_parser("listen", help="transcribe meeting audio and your microphone")
    listen.add_argument(
        "--speaker", help="speaker to capture via loopback (substring; default: default speaker)"
    )
    listen.add_argument(
        "--mic", help="microphone to capture (substring; default: default microphone)"
    )
    listen.add_argument("--no-mic", action="store_true", help="capture meeting audio only")
    listen.add_argument(
        "--min-silence", type=float, default=0.5, help="silence (s) that ends an utterance"
    )
    listen.add_argument("--log-dir", default="logs", help="directory for JSONL transcripts")
    listen.add_argument("--no-log", action="store_true", help="do not write a transcript file")
    listen.add_argument(
        "--save-segments", metavar="DIR", help="also save each utterance as WAV under DIR"
    )
    _add_transcriber_args(listen)
    listen.set_defaults(func=_cmd_listen)

    voice_setup = sub.add_parser(
        "voice-setup", help="download the agent's voice (VOICEVOX; asks you to accept its terms)"
    )
    voice_setup.set_defaults(func=_cmd_voice_setup)

    voice_test = sub.add_parser("voice-test", help="speak a sentence with the configured voice")
    voice_test.add_argument("text", nargs="?", default="こんにちは。ボルベックスの音声テストです。")
    voice_test.set_defaults(func=_cmd_voice_test)

    bench = sub.add_parser("bench", help="measure transcription speed on 16 kHz WAV files")
    bench.add_argument("paths", nargs="+", help="WAV files or directories")
    _add_transcriber_args(bench)
    bench.set_defaults(func=_cmd_bench)

    args = parser.parse_args()
    sys.exit(args.func(args))
