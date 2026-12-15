"""Speech output for the agent (VOICEVOX)."""

from volvex.voice.speaker import Speaker, split_sentences
from volvex.voice.voicevox import VoiceStyle, VoicevoxEngine, is_installed, run_setup

__all__ = [
    "Speaker",
    "VoiceStyle",
    "VoicevoxEngine",
    "is_installed",
    "run_setup",
    "split_sentences",
]
