"""Procedural LED masks only: no eyes, fonts, textures, image files or randomness."""
import math


def _ellipse(rx, ry):
    return [(11.5 + rx * math.cos(i * math.tau / 64),
             5.5 + ry * math.sin(i * math.tau / 64)) for i in range(65)]


def _mask(points, columns, rows):
    # Artwork coordinates use a 24x12 grid. Distance to strokes produces a
    # bounded antialiased intensity per LED, not a blurred full-screen image.
    result = []
    for row in range(rows):
        y = row * 11 / (rows - 1)
        for column in range(columns):
            x = column * 23 / (columns - 1)
            distance = 100.0
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                dx, dy = bx - ax, by - ay
                t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / max(1e-9, dx * dx + dy * dy)))
                distance = min(distance, math.hypot(x - ax - t * dx, y - ay - t * dy))
            result.append(max(0.0, min(1.0, (0.92 - distance) / .52)))
    return tuple(result)


def build_patterns(columns=24, rows=12):
    paths = {
        "idle": [(3, 5.4), (5, 6.3), (9, 6.9), (14, 6.9), (18, 6.3), (20, 5.4)],
        "listening": [(4, 5.8), (7, 6.2), (16, 6.2), (19, 5.8)],
        "thinking": [(4, 6), (8, 6.5), (15, 6.5), (19, 6)],
        "happy": [(2, 3.2), (3.5, 5.3), (6.5, 7.4), (10, 8.2), (13, 8.2), (16.5, 7.4), (19.5, 5.3), (21, 3.2)],
        "surprised": _ellipse(3.7, 4.1),
        "tired": [(4, 6.1), (8, 5.8), (15, 5.8), (19, 6.1)],
        "curious": [(3, 6.5), (7, 7), (12, 6.8), (16, 5.6), (20, 4.4)],
    }
    masks = {state: _mask(path, columns, rows) for state, path in paths.items()}
    speaking = [masks["idle"]]
    for i in range(1, 9):
        level = i / 8
        speaking.append(_mask(_ellipse(7.5 - .8 * level, .4 + 3.7 * level), columns, rows))
    return masks, tuple(speaking)
