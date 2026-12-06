"""Validate fbdev geometry and pixel writes without touching a real device."""
import struct
import unittest
from volpe.mouth_framebuffer import decode_info, copy_frame


def info(width=4, height=2, virtual_width=4, virtual_height=2, x=0, y=0, bpp=32):
    values = [0] * 40
    values[:7] = width, height, virtual_width, virtual_height, x, y, bpp
    for index, data in ((8, (16, 8, 0)), (11, (8, 8, 0)), (14, (0, 8, 0)), (17, (24, 8, 0))):
        values[index:index + 3] = data
    return struct.pack('=40I', *values)


class FramebufferTests(unittest.TestCase):
    def test_audited_pi_layout(self):
        data = decode_info(info(720, 576, 720, 576), 2880)
        self.assertEqual((data.width, data.height), (720, 576))
        self.assertEqual(data.masks, (0xff0000, 0xff00, 0xff, 0xff000000))

    def test_contiguous_copy_preserves_byte_order(self):
        data = decode_info(info(), 16)
        pixels = bytes(range(32))
        destination = bytearray(32)
        copy_frame(destination, pixels, data, 16)
        self.assertEqual(destination, pixels)

    def test_stride_padding_and_virtual_offsets_remain_untouched(self):
        data = decode_info(info(2, 2, 4, 4, 1, 1), 20)
        pixels = bytes(range(16))
        destination = bytearray(b'x' * 80)
        copy_frame(destination, pixels, data, 8)
        self.assertEqual(destination[24:32], pixels[:8])
        self.assertEqual(destination[44:52], pixels[8:])
        self.assertEqual(destination[:24], b'x' * 24)
        self.assertEqual(destination[32:44], b'x' * 12)
        self.assertEqual(destination[52:], b'x' * 28)

    def test_unsupported_layout_never_proceeds_to_copy(self):
        for raw, stride in ((info(bpp=16), 16), (info(), 8), (info(2000, 2000, 2000, 2000), 8000),
                            (info(x=3), 16), (info(virtual_height=1), 16)):
            with self.assertRaises(ValueError):
                decode_info(raw, stride)


if __name__ == '__main__':
    unittest.main()
