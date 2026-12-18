"""OS audio input/output."""

from volvex.audio.capture import (
    BLOCK_SIZE,
    SAMPLE_RATE,
    AudioBlock,
    AudioSource,
    DeviceNotFoundError,
    SoundcardSource,
    find_microphone,
    list_devices,
    loopback_source,
)

__all__ = [
    "BLOCK_SIZE",
    "SAMPLE_RATE",
    "AudioBlock",
    "AudioSource",
    "DeviceNotFoundError",
    "SoundcardSource",
    "find_microphone",
    "list_devices",
    "loopback_source",
]
