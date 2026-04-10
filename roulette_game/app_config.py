from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SettingsConfig:
    fullscreen: bool = False
    fps_cap: int = 60
    spin_duration_s: float = 3.2
    show_help: bool = True
    show_bot_chips: bool = False


@dataclass
class BotConfig:
    enabled: bool = True
    name: str = "队友"
    bankroll: int = 1200
    strategy_id: str = "always_red"
    aggression: int = 15


@dataclass
class GameConfig:
    player_bankroll: int = 1500
    bots: list[BotConfig] = field(default_factory=list)

    @staticmethod
    def default() -> "GameConfig":
        return GameConfig(
            player_bankroll=1500,
            bots=[
                BotConfig(enabled=True, name="队友A", bankroll=1200, strategy_id="always_red", aggression=15),
                BotConfig(enabled=True, name="队友B", bankroll=1200, strategy_id="random", aggression=50),
                BotConfig(enabled=True, name="队友C", bankroll=1200, strategy_id="martingale_black", aggression=10),
            ],
        )

