import unittest

from protocol import (
    FRAME_LENGTH,
    PacketSession,
    brightness_payload,
    encode_frame,
    normal_rgb_mode_payload,
    power_payload,
    rgb_payload,
    symphony_mode_payload,
    to_hex,
)


class RhythmProProtocolTests(unittest.TestCase):
    def test_frame_fits_one_gatt_write(self):
        packet = encode_frame(0x10, power_payload(True), counter=1, random_byte=0x5A)
        self.assertEqual(FRAME_LENGTH, 17)
        self.assertEqual(len(packet), 17)
        self.assertEqual(len(power_payload(True)), 8)

    def test_deterministic_power_packets_use_untagged_dart_values(self):
        for on, expected in (
            (True, "2F 5E B2 F8 13 10 53 07 63 4F C4 60 21 90 79 BC EB"),
            (False, "91 79 9C 81 81 84 E3 B5 37 5B 1E 3E 64 D8 D4 7D 38"),
        ):
            with self.subTest(on=on):
                packet = encode_frame(0x10, power_payload(on), counter=1, random_byte=0x5A)
                self.assertEqual(to_hex(packet), expected)

    def test_brightness_percent_scaling_and_floor(self):
        self.assertEqual([brightness_payload(pct)[0] for pct in (10, 25, 50, 75, 100)], [25, 63, 127, 191, 255])
        self.assertEqual(brightness_payload(0)[0], 12)

    def test_rgb_uses_rgb_order_and_floor_scaling(self):
        self.assertEqual(rgb_payload(255, 0, 0)[:3], b"\xff\x00\x00")
        self.assertEqual(rgb_payload(0, 255, 0)[:3], b"\x00\xff\x00")
        self.assertEqual(rgb_payload(0, 0, 255)[:3], b"\x00\x00\xff")
        self.assertEqual(rgb_payload(255, 255, 255, 0)[:3], b"\x19\x19\x19")

    def test_normal_and_symphony_payload_offsets(self):
        normal = normal_rgb_mode_payload(7, 0x12, 0x34, 0x56, 0x78)
        self.assertEqual(normal[:6], b"\x07\x12\x34\x56\x00\x78")
        self.assertEqual(len(normal), 16)
        symphony = symphony_mode_payload(3, 200, 50)
        self.assertEqual((symphony[0], symphony[8], symphony[9]), (3, 200, 130))
        self.assertEqual(len(symphony), 20)

    def test_symphony_mode_tail_is_truncated_by_common_framer(self):
        packet = encode_frame(0x1A, symphony_mode_payload(3, 200, 50), counter=1, random_byte=0x5A)
        from protocol import _XOR_SRC
        crc_low = packet[16]
        key_index = crc_low & 0x1F
        clear = bytes(packet[i] ^ _XOR_SRC[(key_index + i) & 0x1F] for i in range(16))
        # The 20-byte helper's byte 8 brightness and byte 9 speed are not copied.
        self.assertEqual(clear[8:16], bytes([3]) + bytes(7))

    def test_ten_byte_payload_header_exception(self):
        payload = bytes(range(10))
        packet = encode_frame(0x22, payload, counter=1, random_byte=2)
        # XOR the first 16 clear bytes away using the inverse operation.
        # CRC byte is at clear offset 16 and selects the same 32-byte key.
        from protocol import _XOR_SRC
        crc_low = packet[16]
        key_index = crc_low & 0x1F
        clear = bytes(packet[i] ^ _XOR_SRC[(key_index + i) & 0x1F] for i in range(16))
        self.assertEqual(clear[3:5], b"\x08\x09")

    def test_session_increments_counter_and_wraps(self):
        session = PacketSession(counter=0xFFFE, random_source=lambda _bits: 0x5A)
        first = session.power(True)
        second = session.power(False)
        self.assertEqual(session.counter, 0)
        self.assertEqual(len(first), FRAME_LENGTH)
        self.assertNotEqual(first, second)

    def test_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            encode_frame(0x10000, bytes(16), 1, 2)
        with self.assertRaises(ValueError):
            brightness_payload(101)
        with self.assertRaises(ValueError):
            rgb_payload(256, 0, 0)


if __name__ == "__main__":
    unittest.main()
