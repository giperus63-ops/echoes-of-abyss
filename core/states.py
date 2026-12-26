from __future__ import annotations
from dataclasses import dataclass
from enum import Enum, auto


class GameState(Enum):
    MENU = auto()
    CLASS_SELECT = auto()
    META_SHOP = auto()
    PLAYING = auto()
    PAUSED = auto()
    GAME_OVER = auto()
    VICTORY = auto()


@dataclass
class RunStats:
    class_key: str = "wanderer"
    floor: int = 1
    loop_level: int = 0
    seed: int = 0
    kills: int = 0
    rooms_cleared: int = 0
    damage_dealt: float = 0.0
    duration_sec: float = 0.0
    bosses_defeated: int = 0
    victory: bool = False

    @property
    def score(self) -> int:
        return (
            self.kills * 50
            + self.rooms_cleared * 120
            + self.bosses_defeated * 800
            + int(self.damage_dealt * 0.25)
            + (1500 if self.victory else 0)
        )

    @property
    def bonus_shards(self) -> int:
        return self.kills // 4 + self.bosses_defeated * 15 + (30 if self.victory else 0)