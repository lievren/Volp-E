"""Optional Pygame display. 32 cached LED sprites, one tiny grid and one scaled ROI."""
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


class LedRenderer:
    CELL = 20
    LEVELS = 32

    def __init__(self, surface, settings, pygame_module=None):
        if pygame_module is None:
            import pygame as pygame_module
        self.pg, self.surface, self.settings = pygame_module, surface, settings
        self.grid = self.pg.Surface((settings.columns * self.CELL, settings.rows * self.CELL)).convert()
        self.sprites = []
        for level in range(self.LEVELS):
            source = self.pg.Surface((self.CELL * 2, self.CELL * 2)).convert()
            source.fill((0, 0, 0))
            intensity = level / (self.LEVELS - 1)
            # A faint, tight halo: no full-screen blur, additive bloom or strobing.
            for radius, gain in ((18, .035), (16, .07), (14, .15), (12, .92), (10, 1.0)):
                color = tuple(round(channel * intensity * gain) for channel in settings.color)
                self.pg.draw.circle(source, color, (self.CELL, self.CELL), radius)
            # Antialias once at startup, never blur or resample each LED per frame.
            sprite = self.pg.transform.smoothscale(source, (self.CELL, self.CELL))
            self.sprites.append(sprite)
        self._positions = [(column * self.CELL, row * self.CELL)
                           for row in range(settings.rows) for column in range(settings.columns)]
        # Rotate LED positions once; no extra full-screen allocation per frame.
        if settings.rotation == 180:
            self._positions.reverse()
        self._size = None
        self._layout()

    def _layout(self):
        width, height = self.surface.get_size()
        if width * height > 2073600:
            raise ValueError("display exceeds the supported pixel budget")
        scale = min(width * (1 - 2 * self.settings.margin) / self.grid.get_width(),
                    height * (1 - 2 * self.settings.margin) / self.grid.get_height())
        size = (max(1, round(self.grid.get_width() * scale)), max(1, round(self.grid.get_height() * scale)))
        self._scaled = self.pg.Surface(size).convert()
        self._destination = ((width - size[0]) // 2, (height - size[1]) // 2)
        self._size = width, height
        self.surface.fill((0, 0, 0))

    @property
    def cache_bytes(self):
        return sum(s.get_pitch() * s.get_height() for s in self.sprites + [self.grid, self._scaled])

    def draw(self, pixels):
        if len(pixels) != len(self._positions):
            raise ValueError("frame does not match LED grid")
        if self.surface.get_size() != self._size:
            self._layout()
        self.grid.fill((0, 0, 0))
        blits = []
        for intensity, position in zip(pixels, self._positions):
            level = max(0, min(self.LEVELS - 1, round(intensity * (self.LEVELS - 1))))
            if level:
                blits.append((self.sprites[level], position))
        self.grid.blits(blits, doreturn=False)
        self.pg.transform.scale(self.grid, self._scaled.get_size(), self._scaled)
        self.surface.fill((0, 0, 0))
        self.surface.blit(self._scaled, self._destination)
