"""Encoder for Rhythm Pro BLE frames.

This module encodes the app's 17-byte FFF3 frame and the command payloads
whose layouts are visible in the Blutter AOT disassembly.  Effect IDs and a
few UI-specific mode parameters remain caller-supplied because their mapping
is not established by the static artifacts.
"""

from __future__ import annotations

from dataclasses import dataclass
import secrets
from typing import Callable


SERVICE_UUID = "49535343-fe7d-4be5-8fa9-9fafd205e455"
WRITE_CHARACTERISTIC_UUID = "0000fff3-0000-1000-8000-00805f9b34fb"
NOTIFY_CHARACTERISTIC_UUID = "0000fff4-0000-1000-8000-00805f9b34fb"
FRAME_LENGTH = 17
FRAME_CRC_LENGTH = 16

# The Flutter object stores Dart small integers with a tag bit. These are
# the values read by the app, after removing that bit from the stored words.
_XOR_SRC = bytes.fromhex(
    "37 5B 1E 3E 64 D8 D4 7D 85 AF 9B 2E 5E 92 78 02 "
    "4A 43 07 62 4F C4 60 21 90 79 BC 01 90 DE F3 B5"
)


def _crc16_table() -> tuple[int, ...]:
    """Build the same 0x1021, MSB-first table listed in bleData's pool."""
    table: list[int] = []
    for value in range(256):
        crc = value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
        table.append(crc)
    return tuple(table)


_CRC16_TABLE = _crc16_table()


def _byte(value: int, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 0xFF:
        raise ValueError(f"{name} must be an integer from 0 through 255")
    return value


def _percent(value: float, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 100:
        raise ValueError(f"{name} must be from 0 through 100")
    return float(value)


def _rgb_bytes(red: int, green: int, blue: int, level_percent: float = 100) -> tuple[int, int, int]:
    """Mirror rgbValue: floor(channel * (0.1 + 0.9 * level / 100))."""
    level = _percent(level_percent, "level_percent")
    scale = 0.1 + (0.9 * level / 100.0)
    return tuple(int(_byte(channel, name) * scale) for channel, name in (
        (red, "red"), (green, "green"), (blue, "blue")
    ))


def power_payload(on: bool) -> bytes:
    """Payload for BleController.lampOnOff (command 0x10)."""
    if not isinstance(on, bool):
        raise ValueError("on must be a bool")
    return bytes([int(on)]) + bytes(7)


def rgb_payload(red: int, green: int, blue: int, level_percent: float = 100) -> bytes:
    """Payload for BleController.rgbValue (command 0x22)."""
    return bytes(_rgb_bytes(red, green, blue, level_percent)) + bytes(13)


def brightness_payload(percent: float) -> bytes:
    """Payload for modeBrightness (command 0x23), including its 12 floor."""
    percent = _percent(percent, "percent")
    value = max(int(percent * 255.0 / 100.0), 12)
    return bytes([value]) + bytes(15)


def normal_rgb_mode_payload(mode_value: int, red: int, green: int, blue: int, tail_value: int) -> bytes:
    """Payload layout emitted by normalRgbMode (command 0x19).

    The meaning/mapping of mode_value and tail_value in the app's model list
    is not recovered.  Their byte positions are directly visible in AOT.
    """
    payload = bytearray(16)
    payload[0] = _byte(mode_value, "mode_value")
    payload[1:4] = bytes((_byte(red, "red"), _byte(green, "green"), _byte(blue, "blue")))
    payload[5] = _byte(tail_value, "tail_value")
    return bytes(payload)


def symphony_mode_payload(mode_value: int, brightness_byte: int, speed_percent: float) -> bytes:
    """Payload layout emitted by symphonyMode (command 0x1A).

    The app writes mode_value directly at byte 0 and brightness_byte directly
    at byte 8.  Speed maps as floor(percent * 249 / 100) + 6 at byte 9.
    The mode byte's relationship to the UI effect names is unresolved.
    """
    speed_percent = _percent(speed_percent, "speed_percent")
    payload = bytearray(20)
    payload[0] = _byte(mode_value, "mode_value")
    payload[8] = _byte(brightness_byte, "brightness_byte")
    payload[9] = int(speed_percent * 249.0 / 100.0) + 6
    return bytes(payload)


def encode_frame(command: int, payload: bytes | bytearray, counter: int, random_byte: int) -> bytes:
    """Build the final 17-byte FFF3 value for explicit testable state.

    bleData increments its 16-bit counter before putting it on the wire.
    Pass the already-incremented counter here.  The one-byte random value is
    used in clear frame byte 5 and as the initial CRC seed (~value & 0xffff).
    """
    if not isinstance(command, int) or isinstance(command, bool) or not 0 <= command <= 0xFFFF:
        raise ValueError("command must be an integer from 0 through 65535")
    random_byte = _byte(random_byte, "random_byte")
    if not isinstance(counter, int) or isinstance(counter, bool) or not 0 <= counter <= 0xFFFF:
        raise ValueError("counter must be an integer from 0 through 65535")
    if not isinstance(payload, (bytes, bytearray)) or len(payload) < 8:
        raise ValueError("payload must be bytes-like and contain at least 8 bytes")
    if len(payload) > 20:
        raise ValueError("payloads longer than 20 bytes are not emitted by the traced command builders")

    frame = bytearray(FRAME_LENGTH)
    frame[0] = counter & 0xFF
    frame[1] = (counter >> 8) & 0xFF
    frame[2] = 0x20
    if len(payload) == 10:
        frame[3] = payload[8]
        frame[4] = payload[9]
    else:
        frame[3:5] = b"\x80\x11"
    frame[5] = random_byte
    frame[6] = command & 0xFF
    frame[7] = (command >> 8) & 0xFF
    frame[8:16] = payload[:8]

    crc = (~random_byte) & 0xFFFF
    for value in frame[:FRAME_CRC_LENGTH]:
        table_index = (value ^ (crc >> 8)) & 0xFF
        crc = ((crc << 8) & 0xFFFF) ^ _CRC16_TABLE[table_index]
    crc_low = crc & 0xFF
    frame[16] = crc_low

    key_index = crc_low & 0x1F
    for index in range(FRAME_CRC_LENGTH):
        frame[index] ^= _XOR_SRC[(key_index + index) & 0x1F]
    return bytes(frame)


@dataclass
class PacketSession:
    """Stateful writer model: incrementing 16-bit counter + fresh random byte."""

    counter: int = 0
    random_source: Callable[[int], int] = secrets.randbits

    def packet(self, command: int, payload: bytes | bytearray, *, random_byte: int | None = None) -> bytes:
        self.counter = (self.counter + 1) & 0xFFFF
        noise = self.random_source(8) if random_byte is None else random_byte
        return encode_frame(command, payload, self.counter, noise)

    def power(self, on: bool) -> bytes:
        return self.packet(0x10, power_payload(on))

    def rgb(self, red: int, green: int, blue: int, level_percent: float = 100) -> bytes:
        return self.packet(0x22, rgb_payload(red, green, blue, level_percent))

    def brightness(self, percent: float) -> bytes:
        return self.packet(0x23, brightness_payload(percent))

    def normal_rgb_mode(self, mode_value: int, red: int, green: int, blue: int, tail_value: int) -> bytes:
        return self.packet(0x19, normal_rgb_mode_payload(mode_value, red, green, blue, tail_value))

    def symphony_mode(self, mode_value: int, brightness_byte: int, speed_percent: float) -> bytes:
        return self.packet(0x1A, symphony_mode_payload(mode_value, brightness_byte, speed_percent))


def to_hex(packet: bytes) -> str:
    """Return copy-friendly, space-separated uppercase hex."""
    return " ".join(f"{value:02X}" for value in packet)

