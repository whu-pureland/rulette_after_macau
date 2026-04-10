from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RGB:
    r: int
    g: int
    b: int


# Screen
SCREEN_W = 1280
SCREEN_H = 720
FPS = 60


# Colors
BG = RGB(14, 54, 36)
PANEL = RGB(18, 70, 47)
WHITE = RGB(245, 245, 245)
BLACK = RGB(18, 18, 18)
GRAY = RGB(120, 120, 120)
GOLD = RGB(220, 180, 60)

RED = RGB(200, 50, 50)
ROULETTE_BLACK = RGB(25, 25, 25)
GREEN = RGB(40, 140, 80)


EURO_WHEEL_ORDER = [
    0,
    32,
    15,
    19,
    4,
    21,
    2,
    25,
    17,
    34,
    6,
    27,
    13,
    36,
    11,
    30,
    8,
    23,
    10,
    5,
    24,
    16,
    33,
    1,
    20,
    14,
    31,
    9,
    22,
    18,
    29,
    7,
    28,
    12,
    35,
    3,
    26,
]

RED_NUMBERS = {
    1,
    3,
    5,
    7,
    9,
    12,
    14,
    16,
    18,
    19,
    21,
    23,
    25,
    27,
    30,
    32,
    34,
    36,
}

BLACK_NUMBERS = {
    2,
    4,
    6,
    8,
    10,
    11,
    13,
    15,
    17,
    20,
    22,
    24,
    26,
    28,
    29,
    31,
    33,
    35,
}

