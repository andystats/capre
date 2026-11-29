"""A labeled PNG count plot using NumPy and the Python standard library."""

from pathlib import Path
import struct
import zlib

import numpy as np


# Five bitmap columns per character, with the low bit at the top.
FONT = {
    "A": (126, 9, 9, 9, 126), "B": (127, 73, 73, 73, 54), "C": (62, 65, 65, 65, 34),
    "D": (127, 65, 65, 34, 28), "E": (127, 73, 73, 73, 65), "F": (127, 9, 9, 9, 1),
    "G": (62, 65, 73, 73, 122), "H": (127, 8, 8, 8, 127), "I": (0, 65, 127, 65, 0),
    "J": (32, 64, 65, 63, 1), "K": (127, 8, 20, 34, 65), "L": (127, 64, 64, 64, 64),
    "M": (127, 2, 12, 2, 127), "N": (127, 4, 8, 16, 127), "O": (62, 65, 65, 65, 62),
    "P": (127, 9, 9, 9, 6), "Q": (62, 65, 81, 33, 94), "R": (127, 9, 25, 41, 70),
    "S": (38, 73, 73, 73, 50), "T": (1, 1, 127, 1, 1), "U": (63, 64, 64, 64, 63),
    "V": (31, 32, 64, 32, 31), "W": (127, 32, 24, 32, 127), "X": (99, 20, 8, 20, 99),
    "Y": (3, 4, 120, 4, 3), "Z": (97, 81, 73, 69, 67), " ": (0, 0, 0, 0, 0),
    "0": (62, 81, 73, 69, 62), "1": (0, 66, 127, 64, 0), "2": (66, 97, 81, 73, 70),
    "3": (34, 65, 73, 73, 54), "4": (24, 20, 18, 127, 16), "5": (39, 69, 69, 69, 57),
    "6": (60, 74, 73, 73, 48), "7": (1, 113, 9, 5, 3), "8": (54, 73, 73, 73, 54),
    "9": (6, 73, 73, 41, 30), "/": (32, 16, 8, 4, 2),
}


def label(canvas, x, y, text, color, scale=2):
    for char in text.upper():
        for dx, column in enumerate(FONT[char]):
            for dy in range(7):
                if column & (1 << dy):
                    left, top = x + scale * dx, y + scale * dy
                    canvas[top:top+scale, left:left+scale] = color
        x += 6 * scale


def comparison_plot(summary, path):
    canvas = np.full((360, 880, 3), 255, dtype=np.uint8)
    ink, teal, brown = (25, 61, 66), (8, 126, 131), (145, 97, 56)
    label(canvas, 18, 15, "Flagged stays", ink, scale=3)
    label(canvas, 18, 56, "Classifier flip", teal)
    label(canvas, 256, 56, "Oracle recourse within budget", brown)
    for i, row in enumerate(summary.itertuples()):
        y = 95 + i * 66
        label(canvas, 18, y+9, row.mode.replace("_", " "), ink)
        for j, (count, color) in enumerate(((row.model_flips, teal), (row.oracle_recourse, brown))):
            top, left = y + 22*j, 270
            width = round(480 * count / row.n_flagged)
            canvas[top:top+14, left:left+480] = (239, 242, 241)
            canvas[top:top+14, left:left+width] = color
            label(canvas, left+496, top, f"{count}/{row.n_flagged}", color)
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    height, width = canvas.shape[:2]
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    scanlines = b"".join(b"\0" + line.tobytes() for line in canvas)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                           + chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
