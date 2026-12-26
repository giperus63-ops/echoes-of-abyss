from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SAVE_FILE = BASE_DIR / "save_data.json"
TITLE = "Эхо Бездны — Echoes of the Abyss"
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720
FPS = 60
DT_CAP = 0.05
TILE_SIZE = 40
ROOM_TILES_W = 25
ROOM_TILES_H = 17
ROOM_PIXEL_W = ROOM_TILES_W * TILE_SIZE
ROOM_PIXEL_H = ROOM_TILES_H * TILE_SIZE
DOOR_Y_MIN = ROOM_TILES_H // 2 - 1
DOOR_Y_MAX = ROOM_TILES_H // 2 + 1
DOOR_X_MIN = ROOM_TILES_W // 2 - 1
DOOR_X_MAX = ROOM_TILES_W // 2 + 1
INPUT_BUFFER_WINDOW = 0.14
HITSTOP_LIGHT = 0.025
HITSTOP_HEAVY = 0.06
SHARD_META_RATIO = 1.0
WHITE = (245, 245, 250)
BLACK = (10, 10, 16)
UI_BG = (16, 18, 28, 225)
UI_PANEL = (24, 28, 44, 240)
UI_BORDER = (84, 98, 142)
UI_ACCENT = (108, 214, 255)
UI_GOLD = (255, 208, 76)
UI_CRIMSON = (232, 68, 88)
UI_MANA = (76, 152, 255)
UI_GREEN = (82, 224, 134)
UI_MUTED = (148, 158, 186)

@dataclass(frozen=True)
class BiomeConfig:
    floor_num: int
    key: str
    name_ru: str
    subtitle_ru: str
    floor_a: tuple[int, int, int]
    floor_b: tuple[int, int, int]
    wall_top: tuple[int, int, int]
    wall_side: tuple[int, int, int]
    wall_outline: tuple[int, int, int]
    accent: tuple[int, int, int]
    ambient_darkness: tuple[int, int, int, int]
    torch_color: tuple[int, int, int]
    hazard_type: str
    boss_id: str
    enemy_pool: tuple[str, ...]

BIOMES: dict[int, BiomeConfig] = {
    1: BiomeConfig(
        floor_num=1,
        key="catacombs",
        name_ru="Забытые Катакомбы",
        subtitle_ru="Древние своды, где эхо шагов будит кости",
        floor_a=(42, 46, 58),
        floor_b=(36, 40, 52),
        wall_top=(68, 74, 92),
        wall_side=(26, 28, 38),
        wall_outline=(18, 20, 28),
        accent=(240, 168, 72),
        ambient_darkness=(8, 10, 22, 175),
        torch_color=(255, 166, 68),
        hazard_type="spikes",
        boss_id="bone_colossus",
        enemy_pool=("slime", "archer", "charger"),
    ),
    2: BiomeConfig(
        floor_num=2,
        key="caverns",
        name_ru="Споровые Пещеры",
        subtitle_ru="Биолюминесцентная тьма и ядовитые испарения",
        floor_a=(26, 48, 56),
        floor_b=(22, 42, 50),
        wall_top=(44, 82, 92),
        wall_side=(16, 30, 38),
        wall_outline=(10, 20, 26),
        accent=(78, 238, 204),
        ambient_darkness=(6, 18, 24, 180),
        torch_color=(72, 236, 212),
        hazard_type="acid",
        boss_id="spore_matriarch",
        enemy_pool=("slime", "bomber", "mage", "archer"),
    ),
    3: BiomeConfig(
        floor_num=3,
        key="citadel",
        name_ru="Цитадель Расколотого Эха",
        subtitle_ru="Сердце бездны, пульсирующее чистой энергией",
        floor_a=(48, 28, 42),
        floor_b=(40, 22, 34),
        wall_top=(82, 46, 66),
        wall_side=(28, 14, 24),
        wall_outline=(16, 8, 14),
        accent=(248, 76, 118),
        ambient_darkness=(18, 6, 16, 185),
        torch_color=(255, 92, 132),
        hazard_type="lava",
        boss_id="echo_architect",
        enemy_pool=("mage", "turret", "charger", "bomber", "archer"),
    ),
}

def get_biome(floor: int) -> BiomeConfig:
    idx = ((floor - 1) % 3) + 1
    return BIOMES[idx]

@dataclass(frozen=True)
class ClassTemplate:
    key: str
    name_ru: str
    title_ru: str
    description_ru: str
    color: tuple[int, int, int]
    accent: tuple[int, int, int]
    max_hp: int
    max_mana: int
    speed: float
    crit_chance: float
    starter_weapons: tuple[str, str]
    skill_id: str
    skill_name_ru: str
    skill_desc_ru: str
    skill_mana_cost: int
    skill_cooldown: float
    starting_potions: int

CLASSES: dict[str, ClassTemplate] = {
    "wanderer": ClassTemplate(
        key="wanderer",
        name_ru="Странник",
        title_ru="Мастер клинка и револьвера",
        description_ru="Сбалансированный боец. Клинок Эха отражает вражеские снаряды, а Импульс зачищает пространство вокруг.",
        color=(72, 168, 255),
        accent=(154, 232, 255),
        max_hp=100,
        max_mana=100,
        speed=235.0,
        crit_chance=0.12,
        starter_weapons=("revolver", "blade"),
        skill_id="echo_nova",
        skill_name_ru="Импульс Эха",
        skill_desc_ru="Взрыв вокруг героя: урон, оглушение и отражение снарядов.",
        skill_mana_cost=35,
        skill_cooldown=6.0,
        starting_potions=2,
    ),
    "shadow": ClassTemplate(
        key="shadow",
        name_ru="Тень",
        title_ru="Ассасин пустоты",
        description_ru="Высокая скорость и шанс крита. Рывок оставляет тень, а активный навык мгновенно переносит к курсору с усилением крита.",
        color=(172, 98, 255),
        accent=(232, 168, 255),
        max_hp=80,
        max_mana=90,
        speed=272.0,
        crit_chance=0.25,
        starter_weapons=("daggers", "blade"),
        skill_id="shadow_blink",
        skill_name_ru="Шаг Тени",
        skill_desc_ru="Телепорт к курсору, урон в точке прибытия и 100% крит на 2.5с.",
        skill_mana_cost=30,
        skill_cooldown=5.0,
        starting_potions=2,
    ),
    "pyromancer": ClassTemplate(
        key="pyromancer",
        name_ru="Пиромант",
        title_ru="Повелитель пепла",
        description_ru="Сжигает орды врагов огненными снарядами и обрушивает огненный шторм, оставляя зоны горения.",
        color=(255, 114, 62),
        accent=(255, 206, 108),
        max_hp=90,
        max_mana=130,
        speed=222.0,
        crit_chance=0.14,
        starter_weapons=("staff", "shotgun"),
        skill_id="meteor_nova",
        skill_name_ru="Огненный Катаклизм",
        skill_desc_ru="Мощный взрыв пепла в области + поджог всех задетых врагов.",
        skill_mana_cost=42,
        skill_cooldown=7.0,
        starting_potions=2,
    ),
}

META_UPGRADES: dict[str, dict] = {
    "vitality": {
        "name_ru": "Живучесть Эха",
        "desc_ru": "+12 к макс. здоровью за уровень",
        "max_level": 5,
        "base_cost": 35,
        "cost_step": 25,
    },
    "might": {
        "name_ru": "Мощь Клинка",
        "desc_ru": "+8% к урону оружия и навыков за уровень",
        "max_level": 5,
        "base_cost": 45,
        "cost_step": 30,
    },
    "agility": {
        "name_ru": "Поступь Ветра",
        "desc_ru": "+5% скорость и -7% откат рывка за уровень",
        "max_level": 5,
        "base_cost": 40,
        "cost_step": 25,
    },
    "fortune": {
        "name_ru": "Зов Осколков",
        "desc_ru": "+15% к золоту и осколкам Эха за уровень",
        "max_level": 5,
        "base_cost": 35,
        "cost_step": 25,
    },
    "ward": {
        "name_ru": "Эгида Бездны",
        "desc_ru": "+1 стартовое зелье и +1 заряд щита на 1-м этаже",
        "max_level": 3,
        "base_cost": 55,
        "cost_step": 45,
    },
}