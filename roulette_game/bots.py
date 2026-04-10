from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional

from roulette_game.model import BetKey, BetKind, BetResult, Player


class BotStrategy:
    name: str = "Bot"

    def place_bets(self, player: Player, rng: random.Random) -> None:  # pragma: no cover
        raise NotImplementedError

    def on_round_end(self, results: list[BetResult]) -> None:
        return

    def summary(self) -> str:
        return self.name


@dataclass
class AlwaysRedStrategy(BotStrategy):
    base_bet: int = 10
    name: str = "稳健红"

    def place_bets(self, player: Player, rng: random.Random) -> None:
        player.add_bet(BetKey(BetKind.RED), min(self.base_bet, player.bankroll))


@dataclass
class RandomStrategy(BotStrategy):
    name: str = "随机怪"
    min_bet: int = 5
    max_bet: int = 50

    def place_bets(self, player: Player, rng: random.Random) -> None:
        if player.bankroll <= 0:
            return

        bet_amount = min(rng.randint(self.min_bet, self.max_bet), player.bankroll)
        roll = rng.random()

        if roll < 0.55:
            key = BetKey(rng.choice([BetKind.RED, BetKind.BLACK, BetKind.ODD, BetKind.EVEN, BetKind.LOW, BetKind.HIGH]))
        elif roll < 0.85:
            key = BetKey(BetKind.DOZEN, rng.choice([1, 2, 3]))
        else:
            key = BetKey(BetKind.STRAIGHT, rng.randint(0, 36))

        player.add_bet(key, bet_amount)


@dataclass
class MartingaleBlackStrategy(BotStrategy):
    name: str = "马丁黑"
    unit: int = 10
    max_bet: int = 320
    _current: int = field(init=False)
    _last_key: Optional[BetKey] = field(init=False, default=None)

    def __post_init__(self) -> None:
        self._current = max(1, int(self.unit))

    def place_bets(self, player: Player, rng: random.Random) -> None:
        if player.bankroll <= 0:
            return
        bet = min(self._current, self.max_bet, player.bankroll)
        key = BetKey(BetKind.BLACK)
        self._last_key = key
        player.add_bet(key, bet)

    def on_round_end(self, results: list[BetResult]) -> None:
        if not self._last_key:
            return
        for r in results:
            if r.key == self._last_key:
                if r.won:
                    self._current = self.unit
                else:
                    self._current = min(self._current * 2, self.max_bet)
                return


@dataclass
class BotPlayer:
    player: Player
    strategy: BotStrategy

    def act(self, rng: random.Random) -> None:
        self.strategy.place_bets(self.player, rng)

    def on_round_end(self, results: list[BetResult]) -> None:
        self.strategy.on_round_end(results)

    def label(self) -> str:
        return f"{self.player.name}（{self.strategy.summary()}）"


STRATEGY_OPTIONS: list[tuple[str, str]] = [
    ("always_red", "稳健红（押红）"),
    ("random", "随机怪（乱押）"),
    ("martingale_black", "马丁黑（押黑翻倍）"),
]


def strategy_label(strategy_id: str) -> str:
    for sid, label in STRATEGY_OPTIONS:
        if sid == strategy_id:
            return label
    return strategy_id


def make_strategy(strategy_id: str, aggression: int) -> BotStrategy:
    a = max(1, int(aggression))
    if strategy_id == "always_red":
        return AlwaysRedStrategy(base_bet=a)
    if strategy_id == "random":
        max_bet = max(5, a)
        return RandomStrategy(min_bet=min(5, max_bet), max_bet=max_bet)
    if strategy_id == "martingale_black":
        return MartingaleBlackStrategy(unit=a)
    return RandomStrategy()


def make_bot_player(name: str, bankroll: int, strategy_id: str, aggression: int) -> BotPlayer:
    player = Player(name=name, bankroll=int(bankroll), is_bot=True)
    return BotPlayer(player=player, strategy=make_strategy(strategy_id=strategy_id, aggression=aggression))
