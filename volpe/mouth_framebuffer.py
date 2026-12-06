"""Explicit Linux fbdev output for the audited Pi's legacy 32-bit framebuffer.

Pygame renders offscreen with SDL dummy; this output copies its native pixels to
fbdev without X11, DRM, OS edits, Python pixel loops, or a privileged service.
Only validated 32-bit RGB/BGR layouts are accepted. Never opens a device unless
the operator/configuration explicitly selects this backend.
"""
import mmap
import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FramebufferInfo:
    width: int
    height: int
    virtual_height: int
    stride: int
    xoffset: int
    yoffset: int
    masks: tuple


def decode_info(raw, stride):
    values = struct.unpack('=40I', raw)
    width, height, virtual_width, virtual_height, xoffset, yoffset, bpp = values[:7]
    channels = [values[index:index + 3] for index in (8, 11, 14, 17)]
    if (bpp != 32 or values[7] != 0 or values[20] != 0
            or width < 1 or height < 1 or width * height > 2073600
            or virtual_width < xoffset + width or virtual_height < yoffset + height
            or stride < virtual_width * 4 or stride * virtual_height > 33554432):
        raise ValueError('unsupported framebuffer geometry')
    if tuple(channels[:3]) not in (((16, 8, 0), (8, 8, 0), (0, 8, 0)),
                                   ((0, 8, 0), (8, 8, 0), (16, 8, 0))):
        raise ValueError('unsupported framebuffer color layout')
    if channels[3] not in ((24, 8, 0), (0, 0, 0), (24, 0, 0)):
        raise ValueError('unsupported framebuffer alpha layout')
    masks = tuple(((1 << length) - 1) << offset if length else 0 for offset, length, _ in channels)
    return FramebufferInfo(width, height, virtual_height, stride, xoffset, yoffset, masks)


def copy_frame(destination, pixels, info, source_pitch):
    row_bytes = info.width * 4
    start = info.yoffset * info.stride + info.xoffset * 4
    if source_pitch == info.stride == row_bytes and info.xoffset == 0:
        destination[start:start + row_bytes * info.height] = pixels[:row_bytes * info.height]
    else:
        for row in range(info.height):
            offset = start + row * info.stride
            destination[offset:offset + row_bytes] = pixels[row * source_pitch:row * source_pitch + row_bytes]


class FramebufferOutput:
    def __init__(self, pygame_module, device='/dev/fb0'):
        import fcntl  # Linux-only, never imported by the Brain or SDL desktop path.
        self._file = open(device, 'r+b', buffering=0)
        self._mapping = None
        try:
            raw = bytearray(160)
            fcntl.ioctl(self._file.fileno(), 0x4600, raw, True)  # FBIOGET_VSCREENINFO, read only
            name = Path(device).name
            stride = int(Path('/sys/class/graphics', name, 'stride').read_text().strip())
            self.info = decode_info(raw, stride)
            self.surface = pygame_module.Surface((self.info.width, self.info.height), 0, 32, self.info.masks)
            self._mapping = mmap.mmap(self._file.fileno(), self.info.stride * self.info.virtual_height,
                                      access=mmap.ACCESS_WRITE)
        except Exception:
            self.close()
            raise

    def present(self):
        buffer = self.surface.get_buffer()
        view = memoryview(buffer)
        try:
            copy_frame(self._mapping, view, self.info, self.surface.get_pitch())
        finally:
            view.release()
            del buffer

    def close(self):
        if self._mapping is not None:
            self._mapping.close()
            self._mapping = None
        self._file.close()
