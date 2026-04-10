from __future__ import annotations

import array
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import pygame

from roulette_game.app_config import GameConfig, SettingsConfig
from roulette_game.bots import STRATEGY_OPTIONS, BotPlayer, make_bot_player
from roulette_game.constants import (
    BG,
    EURO_WHEEL_ORDER,
    GOLD,
    GREEN,
    PANEL,
    RED,
    ROULETTE_BLACK,
    SCREEN_W,
    SCREEN_H,
)
from roulette_game.model import BetKey, BetKind, BetResult, Player, RouletteWheel, number_color


@dataclass
class RectButton:
    rect: pygame.Rect
    label: str
    on_click: Callable[[], None]
    enabled: bool = True


@dataclass
class BetArea:
    rect: pygame.Rect
    key: BetKey


@dataclass
class ToggleControl:
    rect: pygame.Rect
    label: str
    get_value: Callable[[], bool]
    set_value: Callable[[bool], None]


@dataclass
class IntStepperControl:
    rect: pygame.Rect
    label_get: Callable[[], str]
    get_value: Callable[[], int]
    set_value: Callable[[int], None]
    step: int
    min_value: int
    max_value: int


@dataclass
class FloatStepperControl:
    rect: pygame.Rect
    label_get: Callable[[], str]
    get_value: Callable[[], float]
    set_value: Callable[[float], None]
    step: float
    min_value: float
    max_value: float
    fmt: Callable[[float], str]


@dataclass
class CycleControl:
    rect: pygame.Rect
    label: str
    options: list[tuple[str, str]]
    get_value: Callable[[], str]
    set_value: Callable[[str], None]


class SpinAnim:
    def __init__(self, start_angle: float, end_angle: float, duration_s: float) -> None:
        self.start_angle = start_angle
        self.end_angle = end_angle
        self.duration_s = max(0.001, duration_s)
        self.t = 0.0

    def update(self, dt: float) -> float:
        self.t = min(self.duration_s, self.t + dt)
        x = self.t / self.duration_s
        # ease-out cubic
        eased = 1 - (1 - x) ** 3
        return (1 - eased) * self.start_angle + eased * self.end_angle

    def done(self) -> bool:
        return self.t >= self.duration_s


class RouletteApp:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("Roulette / 轮盘赌")
        self.settings = SettingsConfig()
        self._apply_display_mode()
        self.clock = pygame.time.Clock()

        self.rng = random.Random()

        self.font = pygame.font.SysFont("Microsoft YaHei", 18)
        self.font_b = pygame.font.SysFont("Microsoft YaHei", 22, bold=True)
        self.font_big = pygame.font.SysFont("Microsoft YaHei", 28, bold=True)

        self.assets_dir = Path(__file__).resolve().parent / "assets"
        self.audio_ok = False
        self._beep_sound: Optional[pygame.mixer.Sound] = None
        self._init_audio()

        self.toast_text = ""
        self.toast_t = 0.0

        self.wheel_surface = self._render_wheel_surface(360)
        self.bg_wheel_angle = 0.0

        self.scene = "menu"  # menu | start_setup | settings | game
        self._should_quit = False

        self.new_game_config = GameConfig.default()

        self.menu_buttons: list[RectButton] = []
        self.start_buttons: list[RectButton] = []
        self.settings_buttons: list[RectButton] = []

        self.start_toggles: list[ToggleControl] = []
        self.start_steppers: list[IntStepperControl] = []
        self.start_cycles: list[CycleControl] = []

        self.settings_toggles: list[ToggleControl] = []
        self.settings_isteppers: list[IntStepperControl] = []
        self.settings_fsteppers: list[FloatStepperControl] = []
        self.settings_cycles: list[CycleControl] = []

        self._layout_menu()
        self._layout_start_setup()
        self._layout_settings()

        self._setup_game(self.new_game_config)

    # ----------------------------
    # Layout / rendering primitives
    # ----------------------------
    def _layout_game(self) -> None:
        self.bet_areas.clear()
        self.rect_by_key.clear()
        self.buttons.clear()

        # Board layout: 0 + 12 cols * 3 rows + 3 column bets on right
        self.board_x = 30
        self.board_y = 90
        # Fit left panel (avoid overlapping the wheel panel at x=740)
        self.cell_w = 50
        self.cell_h = 50
        self.outside_h = 40

        # 0 cell
        zero_rect = pygame.Rect(self.board_x, self.board_y, self.cell_w, self.cell_h * 3)
        self._add_bet_area(zero_rect, BetKey(BetKind.STRAIGHT, 0))

        # numbers 1..36
        for col in range(12):
            for row in range(3):  # 0 top, 2 bottom
                number = 3 * col + (3 - row)
                r = pygame.Rect(
                    self.board_x + self.cell_w * (1 + col),
                    self.board_y + self.cell_h * row,
                    self.cell_w,
                    self.cell_h,
                )
                self._add_bet_area(r, BetKey(BetKind.STRAIGHT, number))

        # Column bets (2:1)
        col_x = self.board_x + self.cell_w * (1 + 12)
        for row in range(3):
            selection = 3 - row  # top row is 3rd column (mod 0), middle is 2nd, bottom is 1st
            r = pygame.Rect(col_x, self.board_y + self.cell_h * row, self.cell_w, self.cell_h)
            self._add_bet_area(r, BetKey(BetKind.COLUMN, selection))

        # Dozens
        dozen_y = self.board_y + self.cell_h * 3
        for i in range(3):
            r = pygame.Rect(self.board_x + self.cell_w * (1 + 4 * i), dozen_y, self.cell_w * 4, self.outside_h)
            self._add_bet_area(r, BetKey(BetKind.DOZEN, i + 1))

        # Even-money row
        em_y = dozen_y + self.outside_h
        labels = [
            ("1-18", BetKey(BetKind.LOW)),
            ("EVEN", BetKey(BetKind.EVEN)),
            ("RED", BetKey(BetKind.RED)),
            ("BLACK", BetKey(BetKind.BLACK)),
            ("ODD", BetKey(BetKind.ODD)),
            ("19-36", BetKey(BetKind.HIGH)),
        ]
        for i, (_label, key) in enumerate(labels):
            r = pygame.Rect(self.board_x + self.cell_w * (1 + 2 * i), em_y, self.cell_w * 2, self.outside_h)
            self._add_bet_area(r, key)

        # Buttons
        btn_y = em_y + self.outside_h + 16
        btn_h = 44
        btn_gap = 12
        btn_w = 180

        self.btn_spin = pygame.Rect(self.board_x, btn_y, btn_w, btn_h)
        self.btn_clear = pygame.Rect(self.board_x + (btn_w + btn_gap), btn_y, btn_w, btn_h)
        self.btn_all_in = pygame.Rect(self.board_x + 2 * (btn_w + btn_gap), btn_y, btn_w, btn_h)

        self.buttons.append(RectButton(self.btn_spin, "SPACE: 开始/下一局", self._on_spin_pressed))
        self.buttons.append(RectButton(self.btn_clear, "C: 清空下注", self._on_clear_pressed))
        self.buttons.append(RectButton(self.btn_all_in, "A: ALL IN", self._on_all_in_pressed))

        # Chip selectors
        self.chip_rects: list[tuple[int, pygame.Rect]] = []
        chips_y = btn_y + btn_h + 12
        chip_x = self.board_x
        for v in self.chips:
            r = pygame.Rect(chip_x, chips_y, 70, 44)
            self.chip_rects.append((v, r))
            chip_x += 78

        # Wheel area
        self.wheel_center = (960, 250)
        self.wheel_radius = 180
        self.wheel_rect = pygame.Rect(self.wheel_center[0] - 180, self.wheel_center[1] - 180, 360, 360)

        # Player panel
        self.panel_rect = pygame.Rect(760, 460, 490, 230)

    def _add_bet_area(self, rect: pygame.Rect, key: BetKey) -> None:
        self.bet_areas.append(BetArea(rect=rect, key=key))
        self.rect_by_key[key] = rect

    def _render_wheel_surface(self, size: int) -> pygame.Surface:
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        cx, cy = size // 2, size // 2
        radius = size * 0.48

        pockets = list(EURO_WHEEL_ORDER)
        n = len(pockets)
        step = 2 * math.pi / n

        for i, num in enumerate(pockets):
            a0 = -math.pi / 2 + i * step
            a1 = a0 + step
            color_name = number_color(num)
            if color_name == "red":
                col = (RED.r, RED.g, RED.b)
            elif color_name == "black":
                col = (ROULETTE_BLACK.r, ROULETTE_BLACK.g, ROULETTE_BLACK.b)
            else:
                col = (GREEN.r, GREEN.g, GREEN.b)

            pts = [(cx, cy)]
            segs = 14
            for s in range(segs + 1):
                a = a0 + (a1 - a0) * (s / segs)
                pts.append((cx + math.cos(a) * radius, cy + math.sin(a) * radius))
            pygame.draw.polygon(surf, col, pts)

        pygame.draw.circle(surf, (220, 220, 220), (cx, cy), int(radius), 3)
        pygame.draw.circle(surf, (180, 180, 180), (cx, cy), int(radius * 0.68), 2)

        # Numbers (small, not rotated for simplicity)
        for i, num in enumerate(pockets):
            a = -math.pi / 2 + (i + 0.5) * step
            tx = cx + math.cos(a) * radius * 0.80
            ty = cy + math.sin(a) * radius * 0.80
            txt = self.font.render(str(num), True, (245, 245, 245))
            rect = txt.get_rect(center=(int(tx), int(ty)))
            surf.blit(txt, rect)

        return surf

    # ----------------------------
    # Scenes / config
    # ----------------------------
    def _apply_display_mode(self) -> None:
        flags = pygame.FULLSCREEN if self.settings.fullscreen else 0
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H), flags)

    def _init_audio(self) -> None:
        self.audio_ok = False
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init()
            self.audio_ok = True
        except pygame.error:
            self.audio_ok = False

    def _toast(self, text: str, duration_s: float = 2.2) -> None:
        self.toast_text = text
        self.toast_t = max(0.0, float(duration_s))

    def _make_beep(self) -> Optional[pygame.mixer.Sound]:
        init = pygame.mixer.get_init()
        if not init:
            return None
        freq, size, channels = init
        if size != -16:
            return None

        duration = 0.22
        hz = 880.0
        frames = max(1, int(freq * duration))
        amp = int(0.30 * 32767)

        buf = array.array("h")
        for i in range(frames):
            t = i / float(freq)
            env = 1.0 - (i / frames)
            v = int(amp * math.sin(2 * math.pi * hz * t) * env)
            if channels == 2:
                buf.extend([v, v])
            else:
                buf.append(v)
        try:
            return pygame.mixer.Sound(buffer=buf.tobytes())
        except pygame.error:
            return None

    def _play_beep(self) -> None:
        if not self.audio_ok:
            return
        if self._beep_sound is None:
            self._beep_sound = self._make_beep()
        if self._beep_sound is not None:
            try:
                self._beep_sound.play()
            except pygame.error:
                return

    def _easter_clip_candidates(self) -> list[Path]:
        base = self.assets_dir
        return [
            base / "my_little_airport_shigewujie_clip.ogg",
            base / "my_little_airport_shigewujie_clip.mp3",
            base / "my_little_airport_shigewujie_clip.wav",
            base / "easter_egg.ogg",
            base / "easter_egg.mp3",
            base / "easter_egg.wav",
        ]

    def _play_easter_clip(self) -> bool:
        if not self.audio_ok:
            return False

        for p in self._easter_clip_candidates():
            if not p.exists():
                continue
            try:
                pygame.mixer.music.stop()
                pygame.mixer.music.load(str(p))
                pygame.mixer.music.play()
                return True
            except pygame.error:
                continue
        return False

    def _setup_game(self, config: GameConfig) -> None:
        self.wheel = RouletteWheel()
        self.human = Player("你", bankroll=int(config.player_bankroll), is_bot=False)
        self.bots = [
            make_bot_player(b.name, b.bankroll, b.strategy_id, b.aggression) for b in config.bots if b.enabled
        ]
        self.players = [self.human] + [b.player for b in self.bots]

        self.selected_chip = 10
        self.chips = [1, 5, 10, 25, 100]

        self.outcome = None
        self.history = []

        self.phase = "betting"  # betting | spinning | result
        self.spin_anim = None
        self.wheel_angle = 0.0
        self.target_number = None
        self.last_round_summaries = {}
        self.all_in_mode = False

        self.bet_areas = []
        self.rect_by_key = {}
        self.buttons = []
        self._layout_game()

        self._start_new_round()

    def _layout_menu(self) -> None:
        self.menu_buttons.clear()
        w, h = 360, 64
        gap = 18
        cx = SCREEN_W // 2
        top = 300

        self.menu_buttons.append(RectButton(pygame.Rect(cx - w // 2, top, w, h), "开始游戏", self._goto_start_setup))
        self.menu_buttons.append(
            RectButton(pygame.Rect(cx - w // 2, top + (h + gap), w, h), "设置", self._goto_settings)
        )
        self.menu_buttons.append(
            RectButton(pygame.Rect(cx - w // 2, top + 2 * (h + gap), w, h), "退出", self._quit)
        )

    def _layout_start_setup(self) -> None:
        self.start_buttons.clear()
        self.start_toggles.clear()
        self.start_steppers.clear()
        self.start_cycles.clear()

        self.start_panel = pygame.Rect(120, 90, 1040, 560)
        x0 = self.start_panel.x + 36
        y = self.start_panel.y + 84

        bankroll_stepper_rect = pygame.Rect(x0, y, 420, 44)
        self.start_steppers.append(
            IntStepperControl(
                rect=bankroll_stepper_rect,
                label_get=lambda: "你的起始资金",
                get_value=lambda: int(self.new_game_config.player_bankroll),
                set_value=lambda v: setattr(self.new_game_config, "player_bankroll", int(v)),
                step=100,
                min_value=100,
                max_value=20000,
            )
        )

        y += 80
        header_y = y
        y += 34

        row_h = 56
        gap = 12
        row_w = self.start_panel.w - 72
        col_enabled = 200
        col_bankroll = 240
        col_strategy = 320
        col_aggr = row_w - (col_enabled + col_bankroll + col_strategy + gap * 3)

        for idx, bot in enumerate(self.new_game_config.bots):
            row_y = y + idx * (row_h + 14)
            x = x0

            enabled_rect = pygame.Rect(x, row_y, col_enabled, row_h)
            self.start_toggles.append(
                ToggleControl(
                    rect=enabled_rect,
                    label=bot.name,
                    get_value=lambda b=bot: bool(b.enabled),
                    set_value=lambda val, b=bot: setattr(b, "enabled", bool(val)),
                )
            )
            x += col_enabled + gap

            bankroll_rect = pygame.Rect(x, row_y, col_bankroll, row_h)
            self.start_steppers.append(
                IntStepperControl(
                    rect=bankroll_rect,
                    label_get=lambda: "资金",
                    get_value=lambda b=bot: int(b.bankroll),
                    set_value=lambda v, b=bot: setattr(b, "bankroll", int(v)),
                    step=100,
                    min_value=0,
                    max_value=20000,
                )
            )
            x += col_bankroll + gap

            strategy_rect = pygame.Rect(x, row_y, col_strategy, row_h)
            self.start_cycles.append(
                CycleControl(
                    rect=strategy_rect,
                    label="策略",
                    options=list(STRATEGY_OPTIONS),
                    get_value=lambda b=bot: str(b.strategy_id),
                    set_value=lambda v, b=bot: setattr(b, "strategy_id", str(v)),
                )
            )
            x += col_strategy + gap

            aggr_rect = pygame.Rect(x, row_y, col_aggr, row_h)
            self.start_steppers.append(
                IntStepperControl(
                    rect=aggr_rect,
                    label_get=lambda b=bot: self._aggression_short(b.strategy_id),
                    get_value=lambda b=bot: int(b.aggression),
                    set_value=lambda v, b=bot: setattr(b, "aggression", int(v)),
                    step=5,
                    min_value=1,
                    max_value=1000,
                )
            )

        btn_w, btn_h = 220, 54
        btn_y = self.start_panel.bottom - 74
        self.start_buttons.append(
            RectButton(
                pygame.Rect(self.start_panel.right - 36 - btn_w, btn_y, btn_w, btn_h),
                "开始",
                self._start_game_from_setup,
            )
        )
        self.start_buttons.append(
            RectButton(
                pygame.Rect(self.start_panel.right - 36 - btn_w * 2 - 14, btn_y, btn_w, btn_h),
                "返回",
                self._goto_menu,
            )
        )
        self.start_buttons.append(
            RectButton(pygame.Rect(self.start_panel.x + 36, btn_y, btn_w, btn_h), "重置默认", self._reset_defaults)
        )

        self.start_header_y = header_y

    def _layout_settings(self) -> None:
        self.settings_buttons.clear()
        self.settings_toggles.clear()
        self.settings_isteppers.clear()
        self.settings_fsteppers.clear()
        self.settings_cycles.clear()

        self.settings_panel = pygame.Rect(220, 120, 840, 520)

        x0 = self.settings_panel.x + 46
        y = self.settings_panel.y + 90
        w = self.settings_panel.w - 92
        h = 50

        self.settings_toggles.append(
            ToggleControl(
                rect=pygame.Rect(x0, y, w, h),
                label="全屏",
                get_value=lambda: bool(self.settings.fullscreen),
                set_value=self._set_fullscreen,
            )
        )
        y += 70

        self.settings_cycles.append(
            CycleControl(
                rect=pygame.Rect(x0, y, w, h),
                label="帧率上限",
                options=[("30", "30 FPS"), ("60", "60 FPS"), ("120", "120 FPS")],
                get_value=lambda: str(int(self.settings.fps_cap)),
                set_value=lambda v: setattr(self.settings, "fps_cap", int(v)),
            )
        )
        y += 70

        self.settings_fsteppers.append(
            FloatStepperControl(
                rect=pygame.Rect(x0, y, w, h),
                label_get=lambda: "轮盘旋转时长",
                get_value=lambda: float(self.settings.spin_duration_s),
                set_value=lambda v: setattr(self.settings, "spin_duration_s", float(v)),
                step=0.2,
                min_value=1.6,
                max_value=6.0,
                fmt=lambda v: f"{v:.1f}s",
            )
        )
        y += 70

        self.settings_toggles.append(
            ToggleControl(
                rect=pygame.Rect(x0, y, w, h),
                label="显示操作提示",
                get_value=lambda: bool(self.settings.show_help),
                set_value=lambda v: setattr(self.settings, "show_help", bool(v)),
            )
        )
        y += 70

        self.settings_toggles.append(
            ToggleControl(
                rect=pygame.Rect(x0, y, w, h),
                label="显示队友下注筹码",
                get_value=lambda: bool(self.settings.show_bot_chips),
                set_value=lambda v: setattr(self.settings, "show_bot_chips", bool(v)),
            )
        )

        btn_w, btn_h = 220, 54
        btn_y = self.settings_panel.bottom - 84
        self.settings_buttons.append(
            RectButton(pygame.Rect(self.settings_panel.right - 46 - btn_w, btn_y, btn_w, btn_h), "返回", self._goto_menu)
        )

    def _goto_menu(self) -> None:
        self.scene = "menu"

    def _goto_start_setup(self) -> None:
        self.scene = "start_setup"

    def _goto_settings(self) -> None:
        self.scene = "settings"

    def _quit(self) -> None:
        self._should_quit = True

    def _reset_defaults(self) -> None:
        self.new_game_config = GameConfig.default()
        self._layout_start_setup()

    def _start_game_from_setup(self) -> None:
        self._setup_game(self.new_game_config)
        self.scene = "game"

    def _set_fullscreen(self, value: bool) -> None:
        self.settings.fullscreen = bool(value)
        self._apply_display_mode()
        # layout depends on window size; re-apply for safety
        self._layout_menu()
        self._layout_start_setup()
        self._layout_settings()
        self._layout_game()

    def _aggression_label(self, strategy_id: str, bot_name: str) -> str:
        short = self._aggression_short(strategy_id)
        return f"{bot_name} {short}".strip()

    def _aggression_short(self, strategy_id: str) -> str:
        if strategy_id == "always_red":
            return "基注"
        if strategy_id == "random":
            return "上限"
        if strategy_id == "martingale_black":
            return "单位"
        return "参数"

    # ----------------------------
    # Game flow
    # ----------------------------
    def _start_new_round(self) -> None:
        self.phase = "betting"
        self.outcome = None
        self.target_number = None
        self.spin_anim = None
        self.all_in_mode = False

        # bots place bets immediately for this round
        for bp in self.bots:
            bp.player.clear_bets()
            bp.act(self.rng)

    def _on_clear_pressed(self) -> None:
        if self.phase != "betting":
            return
        self.human.clear_bets()

    def _on_all_in_pressed(self) -> None:
        if self.phase != "betting":
            self._toast("当前不能 ALL IN（请在下注阶段使用）", 2.0)
            return
        self.all_in_mode = not self.all_in_mode
        if self.all_in_mode:
            self._toast("ALL IN：点击下注区域，押上全部筹码", 2.6)
        else:
            self._toast("ALL IN 已取消", 1.6)

    def _on_spin_pressed(self) -> None:
        if self.phase == "betting":
            self._begin_spin()
        elif self.phase == "result":
            self._start_new_round()

    def _begin_spin(self) -> None:
        self.phase = "spinning"
        self.all_in_mode = False
        self.target_number = self.wheel.spin(self.rng)
        idx = self.wheel.index_of(self.target_number)
        pockets = len(EURO_WHEEL_ORDER)
        step_deg = 360.0 / pockets

        # We want target pocket to end at indicator angle (-90 degrees) under ball at top.
        # Our wheel surface was drawn starting from -90 for pocket 0 index.
        # So rotation angle should be -(idx * step_deg) plus some full spins.
        end_angle = -(idx * step_deg) + 360.0 * self.rng.randint(6, 9)
        start_angle = self.wheel_angle
        duration = float(getattr(self.settings, "spin_duration_s", 3.2))
        self.spin_anim = SpinAnim(start_angle=start_angle, end_angle=end_angle, duration_s=max(0.8, duration))

    def _finish_spin(self) -> None:
        assert self.target_number is not None
        self.outcome = self.target_number
        self.history.append(self.outcome)
        self.history = self.history[-12:]

        self.last_round_summaries.clear()
        for p in self.players:
            results = p.settle(self.outcome)
            self.last_round_summaries[p.name] = results

        for bp in self.bots:
            bp.on_round_end(self.last_round_summaries.get(bp.player.name, []))

        self.phase = "result"

    # ----------------------------
    # Input handling
    # ----------------------------
    def _hit_bet_area(self, pos: tuple[int, int]) -> Optional[tuple[pygame.Rect, BetKey]]:
        for area in self.bet_areas:
            if area.rect.collidepoint(pos):
                return area.rect, area.key
        return None

    def _place_or_remove_bet(self, key: BetKey, add: bool) -> None:
        if self.phase != "betting":
            return
        if add:
            self.human.add_bet(key, self.selected_chip)
        else:
            self.human.remove_bet(key, self.selected_chip)

    def _all_in_on_key(self, key: BetKey) -> None:
        if self.phase != "betting":
            return
        total = self.human.bankroll + self.human.total_staked()
        if total <= 0:
            self._toast("你已经没有筹码了", 2.0)
            return

        self.human.clear_bets()
        stake = self.human.add_bet(key, self.human.bankroll)
        if stake <= 0:
            self._toast("ALL IN 失败（资金不足）", 2.0)
            return

        # Easter egg: all-in on black 24
        if key.kind == BetKind.STRAIGHT and int(key.selection or -1) == 24 and number_color(24) == "black":
            played = self._play_easter_clip()
            if played:
                self._toast("彩蛋触发：音频播放中…", 3.0)
            else:
                self._play_beep()
                self._toast(
                    "彩蛋触发（未找到音频文件）: 放到 roulette_game/assets/my_little_airport_shigewujie_clip.ogg",
                    3.6,
                )

    def _handle_key_game(self, key: int) -> None:
        if key == pygame.K_ESCAPE:
            self._goto_menu()
            return
        if key == pygame.K_a:
            self._on_all_in_pressed()
            return
        if key == pygame.K_SPACE:
            self._on_spin_pressed()
            return
        if key in (pygame.K_c, pygame.K_BACKSPACE):
            self._on_clear_pressed()
            return
        if pygame.K_1 <= key <= pygame.K_5:
            idx = key - pygame.K_1
            if 0 <= idx < len(self.chips):
                self.selected_chip = self.chips[idx]

    def _handle_key(self, key: int) -> None:
        if self.scene == "game":
            self._handle_key_game(key)
            return

        if key == pygame.K_ESCAPE:
            if self.scene in ("start_setup", "settings"):
                self._goto_menu()
            else:
                self._quit()
            return

        if self.scene == "menu" and key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._goto_start_setup()

    def _handle_button_list(self, buttons: list[RectButton], pos: tuple[int, int]) -> bool:
        for b in buttons:
            if b.enabled and b.rect.collidepoint(pos):
                b.on_click()
                return True
        return False

    def _handle_toggle_list(self, toggles: list[ToggleControl], pos: tuple[int, int]) -> bool:
        for t in toggles:
            if t.rect.collidepoint(pos):
                t.set_value(not t.get_value())
                return True
        return False

    def _handle_cycle_list(self, cycles: list[CycleControl], pos: tuple[int, int]) -> bool:
        for c in cycles:
            if not c.rect.collidepoint(pos):
                continue
            ids = [sid for sid, _label in c.options]
            if not ids:
                return True
            cur = c.get_value()
            try:
                idx = ids.index(cur)
            except ValueError:
                idx = 0
            c.set_value(ids[(idx + 1) % len(ids)])
            return True
        return False

    def _stepper_subrects(self, rect: pygame.Rect) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect, pygame.Rect]:
        btn_w = min(42, rect.height)
        value_w = 110
        min_label_w = 90
        if rect.width - btn_w * 2 - value_w < min_label_w:
            value_w = max(60, rect.width - btn_w * 2 - min_label_w)
        value_w = min(140, max(60, int(value_w)))
        label_w = max(0, rect.width - btn_w * 2 - value_w)

        label_rect = pygame.Rect(rect.x, rect.y, label_w, rect.height)
        minus_rect = pygame.Rect(label_rect.right, rect.y, btn_w, rect.height)
        value_rect = pygame.Rect(minus_rect.right, rect.y, value_w, rect.height)
        plus_rect = pygame.Rect(value_rect.right, rect.y, btn_w, rect.height)
        return label_rect, minus_rect, value_rect, plus_rect

    def _handle_int_stepper_list(self, steppers: list[IntStepperControl], pos: tuple[int, int]) -> bool:
        for s in steppers:
            _label_rect, minus_rect, _value_rect, plus_rect = self._stepper_subrects(s.rect)
            if minus_rect.collidepoint(pos):
                cur = int(s.get_value())
                nxt = max(s.min_value, min(s.max_value, cur - int(s.step)))
                s.set_value(nxt)
                return True
            if plus_rect.collidepoint(pos):
                cur = int(s.get_value())
                nxt = max(s.min_value, min(s.max_value, cur + int(s.step)))
                s.set_value(nxt)
                return True
        return False

    def _handle_float_stepper_list(self, steppers: list[FloatStepperControl], pos: tuple[int, int]) -> bool:
        for s in steppers:
            _label_rect, minus_rect, _value_rect, plus_rect = self._stepper_subrects(s.rect)
            if minus_rect.collidepoint(pos):
                cur = float(s.get_value())
                nxt = max(s.min_value, min(s.max_value, cur - float(s.step)))
                s.set_value(round(nxt, 3))
                return True
            if plus_rect.collidepoint(pos):
                cur = float(s.get_value())
                nxt = max(s.min_value, min(s.max_value, cur + float(s.step)))
                s.set_value(round(nxt, 3))
                return True
        return False

    # ----------------------------
    # Drawing
    # ----------------------------
    def _draw_text(self, text: str, x: int, y: int, color=(245, 245, 245), bold: bool = False) -> None:
        f = self.font_b if bold else self.font
        s = f.render(text, True, color)
        self.screen.blit(s, (x, y))

    def _truncate_text(self, font: pygame.font.Font, text: str, max_w: int) -> str:
        if max_w <= 0:
            return ""
        if font.size(text)[0] <= max_w:
            return text
        ell = "…"
        t = text
        while t and font.size(t + ell)[0] > max_w:
            t = t[:-1]
        return (t + ell) if t else ell

    def _draw_text_fit(
        self,
        text: str,
        x: int,
        y: int,
        max_w: int,
        color=(245, 245, 245),
        bold: bool = False,
    ) -> None:
        f = self.font_b if bold else self.font
        self._draw_text(self._truncate_text(f, text, max_w), x, y, color=color, bold=bold)

    def _draw_toast(self) -> None:
        if self.toast_t <= 0.0 or not self.toast_text:
            return

        pad_x = 18
        pad_y = 12
        max_w = SCREEN_W - 120
        text = self._truncate_text(self.font_b, self.toast_text, max_w - pad_x * 2)
        t = self.font_b.render(text, True, (245, 245, 245))

        w = min(max_w, t.get_width() + pad_x * 2)
        h = t.get_height() + pad_y * 2
        rect = pygame.Rect((SCREEN_W - w) // 2, 64, w, h)

        box = pygame.Surface((w, h), pygame.SRCALPHA)
        box.fill((20, 20, 20, 210))
        pygame.draw.rect(box, (GOLD.r, GOLD.g, GOLD.b, 240), box.get_rect(), 2, border_radius=14)
        self.screen.blit(box, rect)
        self.screen.blit(t, t.get_rect(center=rect.center))

    def _draw_button_widget(self, b: RectButton, *, primary: bool = False) -> None:
        mx, my = pygame.mouse.get_pos()
        hovered = b.rect.collidepoint((mx, my))
        enabled = b.enabled

        if not enabled:
            base = (70, 70, 70)
        else:
            if primary:
                base = (85, 150, 105) if not hovered else (105, 175, 125)
            else:
                base = (60, 120, 90) if not hovered else (80, 145, 110)

        pygame.draw.rect(self.screen, base, b.rect, border_radius=12)
        pygame.draw.rect(self.screen, (10, 10, 10), b.rect, 2, border_radius=12)
        t = self.font_b.render(b.label, True, (250, 250, 250))
        self.screen.blit(t, t.get_rect(center=b.rect.center))

    def _draw_toggle_widget(self, t: ToggleControl) -> None:
        mx, my = pygame.mouse.get_pos()
        hovered = t.rect.collidepoint((mx, my))
        value = bool(t.get_value())
        base = (55, 110, 85) if value else (85, 85, 85)
        if hovered:
            base = (base[0] + 15, base[1] + 15, base[2] + 15)

        pygame.draw.rect(self.screen, base, t.rect, border_radius=12)
        pygame.draw.rect(self.screen, (10, 10, 10), t.rect, 2, border_radius=12)

        left_pad = 14

        pill_w = 96 if t.rect.w >= 160 else max(70, t.rect.w - 24)
        pill = pygame.Rect(t.rect.right - pill_w - 12, t.rect.y + 10, pill_w, t.rect.h - 20)
        pill_col = (70, 180, 120) if value else (120, 120, 120)
        pygame.draw.rect(self.screen, pill_col, pill, border_radius=16)
        pygame.draw.rect(self.screen, (10, 10, 10), pill, 2, border_radius=16)
        txt = self.font_b.render("ON" if value else "OFF", True, (10, 10, 10))
        self.screen.blit(txt, txt.get_rect(center=pill.center))

        label_max_w = pill.x - (t.rect.x + left_pad) - 10
        if label_max_w > 12:
            self._draw_text_fit(
                t.label,
                t.rect.x + left_pad,
                t.rect.y + 13,
                label_max_w,
                color=(245, 245, 245),
                bold=True,
            )

    def _draw_cycle_widget(self, c: CycleControl) -> None:
        mx, my = pygame.mouse.get_pos()
        hovered = c.rect.collidepoint((mx, my))

        base = (55, 110, 85) if not hovered else (75, 135, 105)
        pygame.draw.rect(self.screen, base, c.rect, border_radius=12)
        pygame.draw.rect(self.screen, (10, 10, 10), c.rect, 2, border_radius=12)

        ids = [sid for sid, _label in c.options]
        labels = {sid: lbl for sid, lbl in c.options}
        cur = c.get_value()
        if cur not in labels and ids:
            cur = ids[0]
        left = f"{c.label}"
        right = labels.get(cur, cur)
        left_pad = 14
        arrow_space = 34
        label_w = min(150, max(80, int(c.rect.w * 0.28)))
        right_x = c.rect.x + left_pad + label_w + 8
        right_w = max(0, c.rect.right - right_x - arrow_space)

        self._draw_text_fit(left, c.rect.x + left_pad, c.rect.y + 13, label_w, color=(245, 245, 245), bold=True)
        self._draw_text_fit(right, right_x, c.rect.y + 13, right_w, color=(245, 245, 245))

        arrow = self.font_b.render(">", True, (245, 245, 245))
        self.screen.blit(arrow, arrow.get_rect(center=(c.rect.right - 20, c.rect.centery)))

    def _draw_int_stepper_widget(self, s: IntStepperControl) -> None:
        mx, my = pygame.mouse.get_pos()
        hovered = s.rect.collidepoint((mx, my))

        base = (55, 110, 85) if not hovered else (75, 135, 105)
        pygame.draw.rect(self.screen, base, s.rect, border_radius=12)
        pygame.draw.rect(self.screen, (10, 10, 10), s.rect, 2, border_radius=12)

        label_rect, minus_rect, value_rect, plus_rect = self._stepper_subrects(s.rect)
        self._draw_text_fit(s.label_get(), label_rect.x + 14, label_rect.y + 13, label_rect.w - 22, color=(245, 245, 245), bold=True)

        for r, sym in ((minus_rect, "−"), (plus_rect, "+")):
            pygame.draw.rect(self.screen, (240, 240, 240), r, border_radius=10)
            pygame.draw.rect(self.screen, (10, 10, 10), r, 2, border_radius=10)
            txt = self.font_b.render(sym, True, (10, 10, 10))
            self.screen.blit(txt, txt.get_rect(center=r.center))

        pygame.draw.rect(self.screen, (30, 30, 30), value_rect, border_radius=10)
        pygame.draw.rect(self.screen, (10, 10, 10), value_rect, 2, border_radius=10)
        val = self.font_b.render(str(int(s.get_value())), True, (245, 245, 245))
        self.screen.blit(val, val.get_rect(center=value_rect.center))

    def _draw_float_stepper_widget(self, s: FloatStepperControl) -> None:
        mx, my = pygame.mouse.get_pos()
        hovered = s.rect.collidepoint((mx, my))

        base = (55, 110, 85) if not hovered else (75, 135, 105)
        pygame.draw.rect(self.screen, base, s.rect, border_radius=12)
        pygame.draw.rect(self.screen, (10, 10, 10), s.rect, 2, border_radius=12)

        label_rect, minus_rect, value_rect, plus_rect = self._stepper_subrects(s.rect)
        self._draw_text_fit(s.label_get(), label_rect.x + 14, label_rect.y + 13, label_rect.w - 22, color=(245, 245, 245), bold=True)

        for r, sym in ((minus_rect, "−"), (plus_rect, "+")):
            pygame.draw.rect(self.screen, (240, 240, 240), r, border_radius=10)
            pygame.draw.rect(self.screen, (10, 10, 10), r, 2, border_radius=10)
            txt = self.font_b.render(sym, True, (10, 10, 10))
            self.screen.blit(txt, txt.get_rect(center=r.center))

        pygame.draw.rect(self.screen, (30, 30, 30), value_rect, border_radius=10)
        pygame.draw.rect(self.screen, (10, 10, 10), value_rect, 2, border_radius=10)
        val = self.font_b.render(s.fmt(float(s.get_value())), True, (245, 245, 245))
        self.screen.blit(val, val.get_rect(center=value_rect.center))

    def _chip_color(self, value: int) -> tuple[int, int, int]:
        palette = {
            1: (235, 235, 235),
            5: (80, 170, 255),
            10: (80, 220, 140),
            25: (235, 90, 220),
            100: (255, 205, 80),
        }
        return palette.get(value, (220, 220, 220))

    def _draw_chip_stack(self, rect: pygame.Rect, amount: int) -> None:
        if amount <= 0:
            return
        cx, cy = rect.center
        pygame.draw.circle(self.screen, (250, 250, 250), (cx, cy), 16)
        pygame.draw.circle(self.screen, (60, 60, 60), (cx, cy), 16, 2)
        txt = self.font.render(str(amount), True, (10, 10, 10))
        self.screen.blit(txt, txt.get_rect(center=(cx, cy)))

    def _label_for_key(self, key: BetKey) -> str:
        if key.kind == BetKind.STRAIGHT:
            return str(key.selection)
        if key.kind == BetKind.RED:
            return "RED"
        if key.kind == BetKind.BLACK:
            return "BLACK"
        if key.kind == BetKind.ODD:
            return "ODD"
        if key.kind == BetKind.EVEN:
            return "EVEN"
        if key.kind == BetKind.LOW:
            return "1-18"
        if key.kind == BetKind.HIGH:
            return "19-36"
        if key.kind == BetKind.DOZEN:
            return f"{key.selection}st12" if key.selection == 1 else (f"{key.selection}nd12" if key.selection == 2 else "3rd12")
        if key.kind == BetKind.COLUMN:
            return "2:1"
        return key.kind.value

    def _draw_board(self) -> None:
        # background panel
        pygame.draw.rect(self.screen, (PANEL.r, PANEL.g, PANEL.b), pygame.Rect(18, 60, 720, 640), border_radius=14)
        self._draw_text("下注区（左键下注 / 右键撤回；1~5选筹码；A=ALL IN）", 30, 66, color=(230, 230, 230), bold=True)

        for area in self.bet_areas:
            rect, key = area.rect, area.key
            if key.kind == BetKind.STRAIGHT:
                n = int(key.selection or 0)
                c = number_color(n)
                if c == "red":
                    fill = (RED.r, RED.g, RED.b)
                elif c == "black":
                    fill = (ROULETTE_BLACK.r, ROULETTE_BLACK.g, ROULETTE_BLACK.b)
                else:
                    fill = (GREEN.r, GREEN.g, GREEN.b)
            else:
                fill = self._outside_fill(key)

            pygame.draw.rect(self.screen, fill, rect)
            pygame.draw.rect(self.screen, (10, 10, 10), rect, 2)

            label = self._label_for_key(key)
            t = self.font.render(label, True, (245, 245, 245))
            self.screen.blit(t, t.get_rect(center=rect.center))

        # hover highlight
        mx, my = pygame.mouse.get_pos()
        if self.phase == "betting":
            hit = self._hit_bet_area((mx, my))
            if hit:
                r, _k = hit
                pygame.draw.rect(self.screen, (GOLD.r, GOLD.g, GOLD.b), r.inflate(6, 6), 3, border_radius=8)

        # winning number highlight
        if self.phase == "result" and self.outcome is not None:
            win_rect = self.rect_by_key.get(BetKey(BetKind.STRAIGHT, int(self.outcome)))
            if win_rect is not None:
                pygame.draw.rect(self.screen, (GOLD.r, GOLD.g, GOLD.b), win_rect.inflate(10, 10), 5, border_radius=10)

        # show human chip stacks
        for area in self.bet_areas:
            amt = self.human.bets.get(area.key, 0)
            rect = area.rect
            self._draw_chip_stack(rect, amt)

        # optional: show bot chip hints (aggregated)
        if self.settings.show_bot_chips and self.phase == "betting" and self.bots:
            for area in self.bet_areas:
                total = 0
                for bp in self.bots:
                    total += bp.player.bets.get(area.key, 0)
                if total <= 0:
                    continue
                cx, cy = area.rect.center
                pos = (cx + 18, cy - 18)
                pygame.draw.circle(self.screen, (255, 220, 120), pos, 12)
                pygame.draw.circle(self.screen, (40, 40, 40), pos, 12, 2)
                txt = self.font.render(str(total), True, (10, 10, 10))
                self.screen.blit(txt, txt.get_rect(center=pos))

        # Buttons
        for b in self.buttons:
            is_spin = b.rect is self.btn_spin
            is_clear = b.rect is self.btn_clear
            is_all_in = hasattr(self, "btn_all_in") and b.rect is self.btn_all_in

            enabled = True
            if is_spin and self.phase == "spinning":
                enabled = False
            if (is_clear or is_all_in) and self.phase != "betting":
                enabled = False

            if not enabled:
                base = (70, 70, 70)
            else:
                base = (60, 120, 90)
                if is_all_in and self.all_in_mode:
                    base = (160, 90, 70)

            pygame.draw.rect(self.screen, base, b.rect, border_radius=10)
            pygame.draw.rect(self.screen, (10, 10, 10), b.rect, 3 if (is_all_in and self.all_in_mode) else 2, border_radius=10)
            label = b.label
            if is_spin:
                if self.phase == "betting":
                    label = "SPACE: 开始旋转"
                elif self.phase == "spinning":
                    label = "旋转中…"
                else:
                    label = "SPACE: 下一局"
            elif is_all_in:
                label = "ALL IN: 选下注" if self.all_in_mode else "A: ALL IN"
            t = self.font_b.render(label, True, (250, 250, 250))
            self.screen.blit(t, t.get_rect(center=b.rect.center))

        # Chip selectors
        for v, r in self.chip_rects:
            active = v == self.selected_chip
            col = self._chip_color(v)
            pygame.draw.rect(self.screen, col, r, border_radius=10)
            pygame.draw.rect(self.screen, (10, 10, 10), r, 3 if active else 2, border_radius=10)
            t = self.font_b.render(str(v), True, (10, 10, 10))
            self.screen.blit(t, t.get_rect(center=r.center))

        info_y = (self.chip_rects[0][1].bottom + 10) if self.chip_rects else (self.btn_spin.bottom + 12)
        self._draw_text(f"你的资金: {self.human.bankroll}", self.board_x, info_y, bold=True)
        self._draw_text(f"本轮下注: {self.human.total_staked()}", self.board_x + 190, info_y)
        if self.settings.show_help:
            hint = "ALL IN 模式：点下注区" if self.all_in_mode else "ESC: 返回菜单"
            self._draw_text(hint, self.board_x + 420, info_y, color=(220, 220, 220))

    def _draw_wheel(self) -> None:
        pygame.draw.rect(self.screen, (PANEL.r, PANEL.g, PANEL.b), pygame.Rect(740, 60, 520, 380), border_radius=14)
        self._draw_text("轮盘", 760, 70, bold=True)

        rotated = pygame.transform.rotozoom(self.wheel_surface, self.wheel_angle, 1.0)
        rr = rotated.get_rect(center=self.wheel_center)
        self.screen.blit(rotated, rr)

        # indicator + ball at top
        cx, cy = self.wheel_center
        pygame.draw.polygon(
            self.screen,
            (250, 250, 250),
            [(cx, cy - self.wheel_radius - 6), (cx - 14, cy - self.wheel_radius + 22), (cx + 14, cy - self.wheel_radius + 22)],
        )
        pygame.draw.circle(self.screen, (245, 245, 245), (cx, cy - int(self.wheel_radius * 0.78)), 8)
        pygame.draw.circle(self.screen, (40, 40, 40), (cx, cy - int(self.wheel_radius * 0.78)), 8, 2)

        if self.phase == "result" and self.outcome is not None:
            c = number_color(self.outcome)
            if c == "red":
                col = (RED.r, RED.g, RED.b)
            elif c == "black":
                col = (ROULETTE_BLACK.r, ROULETTE_BLACK.g, ROULETTE_BLACK.b)
            else:
                col = (GREEN.r, GREEN.g, GREEN.b)
            pygame.draw.rect(self.screen, col, pygame.Rect(760, 110, 120, 44), border_radius=10)
            pygame.draw.rect(self.screen, (10, 10, 10), pygame.Rect(760, 110, 120, 44), 2, border_radius=10)
            t = self.font_big.render(str(self.outcome), True, (245, 245, 245))
            self.screen.blit(t, t.get_rect(center=(820, 132)))

        if self.phase == "result" and self.outcome is not None:
            self._draw_text("结果已结算，按 SPACE 下一局", 900, 120, color=(240, 240, 240))
        elif self.phase == "betting":
            self._draw_text("下注中，按 SPACE 开始旋转", 900, 120, color=(240, 240, 240))
        else:
            self._draw_text("旋转中…", 900, 120, color=(240, 240, 240))

        # history
        hx = 760
        hy = 170
        self._draw_text("最近:", hx, hy, bold=True)
        hx += 55
        for n in reversed(self.history[-10:]):
            c = number_color(n)
            if c == "red":
                col = (RED.r, RED.g, RED.b)
            elif c == "black":
                col = (ROULETTE_BLACK.r, ROULETTE_BLACK.g, ROULETTE_BLACK.b)
            else:
                col = (GREEN.r, GREEN.g, GREEN.b)
            r = pygame.Rect(hx, hy - 6, 34, 28)
            pygame.draw.rect(self.screen, col, r, border_radius=6)
            pygame.draw.rect(self.screen, (10, 10, 10), r, 2, border_radius=6)
            t = self.font.render(str(n), True, (245, 245, 245))
            self.screen.blit(t, t.get_rect(center=r.center))
            hx += 38

    def _draw_player_panel(self) -> None:
        pygame.draw.rect(self.screen, (PANEL.r, PANEL.g, PANEL.b), self.panel_rect, border_radius=14)
        inner = self.panel_rect.inflate(-24, -24)
        prev_clip = self.screen.get_clip()
        self.screen.set_clip(inner)

        x, y = inner.x, inner.y
        max_w = inner.w
        line_h = self.font.get_linesize()
        gap = 6

        self._draw_text_fit("玩家面板", x, y, max_w, bold=True)
        y += line_h + 8

        for p in self.players:
            if y + line_h > inner.bottom:
                break
            is_human = p is self.human
            name = p.name
            if not is_human:
                for bp in self.bots:
                    if bp.player is p:
                        name = bp.label()
                        break
            line = f"{name}: 资金 {p.bankroll}"
            self._draw_text_fit(
                line,
                x,
                y,
                max_w,
                color=(245, 245, 245) if is_human else (220, 220, 220),
                bold=is_human,
            )
            y += line_h

            bet_summary = self._bets_to_text(p)
            if bet_summary and y + line_h <= inner.bottom:
                self._draw_text_fit(f"下注: {bet_summary}", x, y, max_w, color=(200, 200, 200))
                y += line_h

            y += gap

        if self.phase == "result" and self.outcome is not None and y + line_h <= inner.bottom:
            self._draw_text_fit("本局结算（你）:", x, y, max_w, bold=True)
            y += line_h

            available = max(0, inner.bottom - y)
            max_lines = max(0, available // line_h)
            for r in self.last_round_summaries.get(self.human.name, [])[: int(max_lines)]:
                s = self._result_line(r)
                self._draw_text_fit(s, x, y, max_w, color=(230, 230, 230))
                y += line_h

        self.screen.set_clip(prev_clip)

    def _bets_to_text(self, p: Player) -> str:
        if not p.bets:
            return ""
        parts: list[str] = []
        # keep short
        for k, amt in list(p.bets.items())[:4]:
            parts.append(f"{self._label_for_key(k)} {amt}")
        if len(p.bets) > 4:
            parts.append("…")
        return ", ".join(parts)

    def _result_line(self, r: BetResult) -> str:
        label = self._label_for_key(r.key)
        if r.won:
            return f"{label}: 下注 {r.stake} → 赢 {r.payout}"
        return f"{label}: 下注 {r.stake} → 输"

    def _outside_fill(self, key: BetKey) -> tuple[int, int, int]:
        if key.kind == BetKind.RED:
            return (RED.r, RED.g, RED.b)
        if key.kind == BetKind.BLACK:
            return (ROULETTE_BLACK.r, ROULETTE_BLACK.g, ROULETTE_BLACK.b)
        if key.kind in (BetKind.ODD, BetKind.EVEN):
            return (45, 95, 75)
        if key.kind in (BetKind.LOW, BetKind.HIGH):
            return (40, 100, 80)
        if key.kind in (BetKind.DOZEN, BetKind.COLUMN):
            return (35, 110, 70)
        return (35, 110, 70)

    # ----------------------------
    # Main loop
    # ----------------------------
    def run(self) -> None:
        running = True
        while running:
            fps = int(self.settings.fps_cap) if int(self.settings.fps_cap) > 0 else 60
            fps = max(30, min(240, fps))
            dt = self.clock.tick(fps) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    self._handle_key(event.key)
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    self._handle_mouse(event)

            self._update(dt)
            self._draw()
            if self._should_quit:
                running = False

        pygame.quit()

    def _handle_mouse_game(self, event: pygame.event.Event) -> None:
        pos = pygame.mouse.get_pos()

        # buttons
        for b in self.buttons:
            if not b.rect.collidepoint(pos):
                continue
            is_spin = b.rect is self.btn_spin
            is_clear = b.rect is self.btn_clear
            is_all_in = hasattr(self, "btn_all_in") and b.rect is self.btn_all_in
            if is_spin and self.phase == "spinning":
                return
            if (is_clear or is_all_in) and self.phase != "betting":
                return
            if b.enabled:
                b.on_click()
            return

        # chip select
        for v, r in self.chip_rects:
            if r.collidepoint(pos):
                self.selected_chip = v
                return

        hit = self._hit_bet_area(pos)
        if not hit:
            return
        _rect, key = hit
        if event.button == 1:
            if self.all_in_mode:
                self.all_in_mode = False
                self._all_in_on_key(key)
                return
            self._place_or_remove_bet(key, add=True)
        elif event.button == 3:
            self._place_or_remove_bet(key, add=False)

    def _handle_mouse(self, event: pygame.event.Event) -> None:
        pos = pygame.mouse.get_pos()

        if self.scene == "game":
            self._handle_mouse_game(event)
            return

        if event.button != 1:
            return

        if self.scene == "menu":
            self._handle_button_list(self.menu_buttons, pos)
            return

        if self.scene == "start_setup":
            if self._handle_button_list(self.start_buttons, pos):
                return
            if self._handle_toggle_list(self.start_toggles, pos):
                return
            if self._handle_cycle_list(self.start_cycles, pos):
                return
            self._handle_int_stepper_list(self.start_steppers, pos)
            return

        if self.scene == "settings":
            if self._handle_button_list(self.settings_buttons, pos):
                return
            if self._handle_toggle_list(self.settings_toggles, pos):
                return
            if self._handle_cycle_list(self.settings_cycles, pos):
                return
            if self._handle_float_stepper_list(self.settings_fsteppers, pos):
                return
            self._handle_int_stepper_list(self.settings_isteppers, pos)
            return

    def _update(self, dt: float) -> None:
        if self.toast_t > 0.0:
            self.toast_t = max(0.0, self.toast_t - dt)
            if self.toast_t == 0.0:
                self.toast_text = ""

        if self.scene == "game":
            if self.phase == "spinning" and self.spin_anim is not None:
                self.wheel_angle = self.spin_anim.update(dt)
                if self.spin_anim.done():
                    self.wheel_angle = self.spin_anim.end_angle
                    self.spin_anim = None
                    self._finish_spin()
            return

        # subtle background animation on menus
        self.bg_wheel_angle = (self.bg_wheel_angle + dt * 22.0) % 360.0

    def _draw_menu(self) -> None:
        self.screen.fill((BG.r, BG.g, BG.b))
        rotated = pygame.transform.rotozoom(self.wheel_surface, self.bg_wheel_angle, 1.6)
        rotated.set_alpha(70)
        rr = rotated.get_rect(center=(SCREEN_W // 2, SCREEN_H // 2 + 10))
        self.screen.blit(rotated, rr)

        title = "Roulette 轮盘赌"
        t = self.font_big.render(title, True, (GOLD.r, GOLD.g, GOLD.b))
        self.screen.blit(t, t.get_rect(center=(SCREEN_W // 2, 160)))

        sub = self.font.render("ENTER: 开始   ESC: 退出", True, (235, 235, 235))
        self.screen.blit(sub, sub.get_rect(center=(SCREEN_W // 2, 198)))

        for i, b in enumerate(self.menu_buttons):
            self._draw_button_widget(b, primary=(i == 0))

    def _draw_start_setup(self) -> None:
        self.screen.fill((BG.r, BG.g, BG.b))

        rotated = pygame.transform.rotozoom(self.wheel_surface, self.bg_wheel_angle, 1.45)
        rotated.set_alpha(55)
        rr = rotated.get_rect(center=(SCREEN_W // 2 + 280, SCREEN_H // 2 + 10))
        self.screen.blit(rotated, rr)

        pygame.draw.rect(self.screen, (PANEL.r, PANEL.g, PANEL.b), self.start_panel, border_radius=16)
        pygame.draw.rect(self.screen, (10, 10, 10), self.start_panel, 2, border_radius=16)

        self._draw_text("开始游戏", self.start_panel.x + 36, self.start_panel.y + 26, bold=True)
        self._draw_text("ESC: 返回菜单", self.start_panel.right - 170, self.start_panel.y + 30, color=(220, 220, 220))

        # player bankroll
        if self.start_steppers:
            self._draw_int_stepper_widget(self.start_steppers[0])

        # bots header
        header_y = getattr(self, "start_header_y", self.start_panel.y + 160)
        self._draw_text("队友配置（点策略可切换；点 ± 调整数值）", self.start_panel.x + 36, header_y, color=(230, 230, 230), bold=True)

        # column hints (above first row)
        if self.start_toggles and len(self.start_steppers) >= 3 and self.start_cycles:
            y0 = self.start_toggles[0].rect.y - 22
            self._draw_text("启用/名称", self.start_toggles[0].rect.x, y0, color=(210, 210, 210))
            self._draw_text("资金", self.start_steppers[1].rect.x, y0, color=(210, 210, 210))
            self._draw_text("策略", self.start_cycles[0].rect.x, y0, color=(210, 210, 210))
            self._draw_text("参数", self.start_steppers[2].rect.x, y0, color=(210, 210, 210))

        for t in self.start_toggles:
            self._draw_toggle_widget(t)
        for c in self.start_cycles:
            self._draw_cycle_widget(c)
        for s in self.start_steppers[1:]:
            self._draw_int_stepper_widget(s)

        for b in self.start_buttons:
            self._draw_button_widget(b, primary=(b.label == "开始"))

    def _draw_settings(self) -> None:
        self.screen.fill((BG.r, BG.g, BG.b))

        rotated = pygame.transform.rotozoom(self.wheel_surface, self.bg_wheel_angle, 1.4)
        rotated.set_alpha(50)
        rr = rotated.get_rect(center=(SCREEN_W // 2 + 260, SCREEN_H // 2 + 10))
        self.screen.blit(rotated, rr)

        pygame.draw.rect(self.screen, (PANEL.r, PANEL.g, PANEL.b), self.settings_panel, border_radius=16)
        pygame.draw.rect(self.screen, (10, 10, 10), self.settings_panel, 2, border_radius=16)
        self._draw_text("设置", self.settings_panel.x + 46, self.settings_panel.y + 30, bold=True)
        self._draw_text("ESC: 返回菜单", self.settings_panel.right - 170, self.settings_panel.y + 34, color=(220, 220, 220))

        for t in self.settings_toggles:
            self._draw_toggle_widget(t)
        for c in self.settings_cycles:
            self._draw_cycle_widget(c)
        for s in self.settings_isteppers:
            self._draw_int_stepper_widget(s)
        for s in self.settings_fsteppers:
            self._draw_float_stepper_widget(s)

        for b in self.settings_buttons:
            self._draw_button_widget(b, primary=True)

    def _draw_game(self) -> None:
        self.screen.fill((BG.r, BG.g, BG.b))
        title = "Roulette 轮盘赌（欧洲盘）"
        t = self.font_big.render(title, True, (GOLD.r, GOLD.g, GOLD.b))
        self.screen.blit(t, (30, 20))

        self._draw_board()
        self._draw_wheel()
        self._draw_player_panel()

        if self.settings.show_help:
            hint = self.font.render("SPACE 旋转/下一局   C 清空下注   A ALL IN   右键撤回   1~5 选筹码   ESC 菜单", True, (225, 225, 225))
            self.screen.blit(hint, (30, SCREEN_H - 34))

    def _draw(self) -> None:
        if self.scene == "menu":
            self._draw_menu()
        elif self.scene == "start_setup":
            self._draw_start_setup()
        elif self.scene == "settings":
            self._draw_settings()
        else:
            self._draw_game()

        self._draw_toast()
        pygame.display.flip()
