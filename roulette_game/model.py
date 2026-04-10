from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional

from roulette_game.constants import BLACK_NUMBERS, EURO_WHEEL_ORDER, RED_NUMBERS


class BetKind(str, Enum):
    STRAIGHT = "straight"  # selection = 0..36
    RED = "red"
    BLACK = "black"
    ODD = "odd"
    EVEN = "even"
    LOW = "low"  # 1..18
    HIGH = "high"  # 19..36
    DOZEN = "dozen"  # selection = 1/2/3
    COLUMN = "column"  # selection = 1/2/3 (1st/2nd/3rd column on felt)


@dataclass(frozen=True)
class BetKey:
    kind: BetKind
    selection: Optional[int] = None


def number_color(n: int) -> str:
    if n == 0:
        return "green"
    if n in RED_NUMBERS:
        return "red"
    return "black"


def payout_ratio(key: BetKey) -> int:
    if key.kind == BetKind.STRAIGHT:
        return 35
    if key.kind in (BetKind.RED, BetKind.BLACK, BetKind.ODD, BetKind.EVEN, BetKind.LOW, BetKind.HIGH):
        return 1
    if key.kind in (BetKind.DOZEN, BetKind.COLUMN):
        return 2
    raise ValueError(f"Unknown bet kind: {key.kind}")


def is_winner(key: BetKey, outcome: int) -> bool:
    if key.kind == BetKind.STRAIGHT:
        return key.selection == outcome

    if outcome == 0:
        return False

    if key.kind == BetKind.RED:
        return outcome in RED_NUMBERS
    if key.kind == BetKind.BLACK:
        return outcome in BLACK_NUMBERS
    if key.kind == BetKind.ODD:
        return outcome % 2 == 1
    if key.kind == BetKind.EVEN:
        return outcome % 2 == 0
    if key.kind == BetKind.LOW:
        return 1 <= outcome <= 18
    if key.kind == BetKind.HIGH:
        return 19 <= outcome <= 36
    if key.kind == BetKind.DOZEN:
        if key.selection == 1:
            return 1 <= outcome <= 12
        if key.selection == 2:
            return 13 <= outcome <= 24
        if key.selection == 3:
            return 25 <= outcome <= 36
        return False
    if key.kind == BetKind.COLUMN:
        # columns on felt are determined by outcome mod 3:
        # 1st column: 1,4,7,...,34 (mod 3 == 1)
        # 2nd column: 2,5,8,...,35 (mod 3 == 2)
        # 3rd column: 3,6,9,...,36 (mod 3 == 0)
        if key.selection not in (1, 2, 3):
            return False
        mod = outcome % 3
        if key.selection == 3:
            return mod == 0
        return mod == key.selection

    raise ValueError(f"Unknown bet kind: {key.kind}")


@dataclass
class BetResult:
    key: BetKey
    stake: int
    won: bool
    payout: int  # total returned, including stake, if won; otherwise 0


@dataclass
class Player:
    name: str
    bankroll: int = 1000
    is_bot: bool = False
    bets: dict[BetKey, int] = field(default_factory=dict)

    def total_staked(self) -> int:
        return sum(self.bets.values())

    def add_bet(self, key: BetKey, amount: int) -> int:
        if amount <= 0 or self.bankroll <= 0:
            return 0
        amount = min(amount, self.bankroll)
        self.bankroll -= amount
        self.bets[key] = self.bets.get(key, 0) + amount
        return amount

    def remove_bet(self, key: BetKey, amount: int) -> int:
        if amount <= 0:
            return 0
        existing = self.bets.get(key, 0)
        if existing <= 0:
            return 0
        take = min(amount, existing)
        remaining = existing - take
        if remaining <= 0:
            self.bets.pop(key, None)
        else:
            self.bets[key] = remaining
        self.bankroll += take
        return take

    def clear_bets(self) -> int:
        refunded = self.total_staked()
        self.bankroll += refunded
        self.bets.clear()
        return refunded

    def settle(self, outcome: int) -> list[BetResult]:
        results: list[BetResult] = []
        for key, stake in list(self.bets.items()):
            won = is_winner(key, outcome)
            if won:
                ratio = payout_ratio(key)
                payout = stake * (ratio + 1)
                self.bankroll += payout
            else:
                payout = 0
            results.append(BetResult(key=key, stake=stake, won=won, payout=payout))
        self.bets.clear()
        return results


class RouletteWheel:
    def __init__(self) -> None:
        self.order = list(EURO_WHEEL_ORDER)

    def spin(self, rng) -> int:
        return rng.choice(self.order)

    def index_of(self, number: int) -> int:
        return self.order.index(number)

    def pockets(self) -> Iterable[int]:
        return self.order

