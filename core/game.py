from __future__ import annotations
import math
import random
from pathlib import Path
from typing import Any
import pygame
from game.config import (
    DT_CAP,
    FPS,
    ROOM_PIXEL_H,
    ROOM_PIXEL_W,
    ROOM_TILES_H,
    ROOM_TILES_W,
    SAVE_FILE,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    TILE_SIZE,
    TITLE,
    UI_ACCENT,
    UI_CRIMSON,
    UI_GOLD,
    UI_GREEN,
    WHITE,
)
from game.core.states import GameState, RunStats
from game.engine.audio import AudioEngine
from game.engine.core import Camera, InputManager, SaveSystem
from game.engine.graphics import LightingEngine, ParticleSystem, SpriteFactory
from game.entities.base import MeleeArc, Pickup, Projectile
from game.entities.bosses import Boss
from game.entities.enemies import Enemy
from game.entities.player import Player
from game.systems.arsenal import RELICS, random_relic_key
from game.systems.combat import CombatEngine
from game.ui.hud import HUD, FloatingTextManager
from game.ui.screens import ScreenRenderer
from game.world.dungeon import DungeonFloor, RoomData, RoomType
from game.world.interactables import GroundHazard, Interactable
from game.world.pathfinding import TileType


class Game:

    def __init__(
        self,
        seed: int | None = None,
        headless: bool = False,
        save_path: Path | None = None,
    ) -> None:
        if not pygame.get_init():
            pygame.init()
        self.headless = headless
        if headless:
            self.screen = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
        else:
            self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
            pygame.display.set_caption(TITLE)
        self.clock = pygame.time.Clock()
        self.running = True
        self.time_s: float = 0.0

        self.save = SaveSystem(save_path or SAVE_FILE)
        self.inp = InputManager()
        self.camera = Camera(SCREEN_WIDTH, SCREEN_HEIGHT)
        self.audio = AudioEngine(
            muted=bool(self.save.data["settings"].get("muted", False)),
            music_enabled=bool(self.save.data["settings"].get("music", True)),
        )
        self.sprites = SpriteFactory()
        self.particles = ParticleSystem(self.sprites)
        self.lighting = LightingEngine(self.sprites, SCREEN_WIDTH, SCREEN_HEIGHT)
        self.float_text = FloatingTextManager()
        self.combat = CombatEngine(self.particles, self.camera, self.audio)
        self.hud = HUD()
        self.screens = ScreenRenderer(self.sprites)

        self.state = GameState.MENU
        self.base_seed = seed if seed is not None else random.randint(1000, 999999)
        self.stats = RunStats(seed=self.base_seed)
        self.floor: DungeonFloor | None = None
        self.current_room: RoomData | None = None
        self.player: Player | None = None
        self.enemies: list[Enemy] = []
        self.projectiles: list[Projectile] = []
        self.melee_arcs: list[MeleeArc] = []
        self.active_boss: Boss | None = None

        self.hitstop_timer: float = 0.0
        self.wave_delay_timer: float = 0.0
        self.banner_text: str | None = None
        self.banner_timer: float = 0.0
        self.fire_trail_cd: float = 0.0
        self.show_big_map: bool = False
        self._end_recorded: bool = False

    def show_banner(self, text: str, duration: float = 2.6) -> None:
        self.banner_text = text
        self.banner_timer = duration

    def start_new_run(self, class_key: str) -> None:
        self.save.clear_active_run()
        self.base_seed = random.randint(1000, 999999)
        self.stats = RunStats(class_key=class_key, floor=1, loop_level=0, seed=self.base_seed)
        self._end_recorded = False
        self.player = Player(
            class_key=class_key,
            x=ROOM_PIXEL_W / 2,
            y=ROOM_PIXEL_H / 2,
            meta_upgrades=self.save.data["meta_upgrades"],
        )
        self._load_floor(1, save_checkpoint=True)
        self.state = GameState.PLAYING

    def continue_saved_run(self) -> None:
        snap = self.save.data.get("active_run")
        if not isinstance(snap, dict):
            self.state = GameState.CLASS_SELECT
            return
        class_key = str(snap.get("class_key", "wanderer"))
        floor_num = max(1, int(snap.get("floor", 1)))
        seed = int(snap.get("seed", self.base_seed))
        loop_level = int(snap.get("loop_level", 0))
        self.base_seed = seed
        self.stats = RunStats(class_key=class_key, floor=floor_num, loop_level=loop_level, seed=seed)
        self._end_recorded = False
        self.player = Player(class_key=class_key, x=ROOM_PIXEL_W / 2, y=ROOM_PIXEL_H / 2)
        self.player.apply_save_dict(snap.get("player", {}))
        self._load_floor(floor_num, save_checkpoint=False)
        self.state = GameState.PLAYING

    def _save_floor_checkpoint(self) -> None:
        if not self.player:
            return
        self.save.save_active_run(
            {
                "class_key": self.player.class_key,
                "floor": self.stats.floor,
                "loop_level": self.stats.loop_level,
                "seed": self.base_seed,
                "player": self.player.to_save_dict(),
            }
        )

    def _load_floor(self, floor_num: int, save_checkpoint: bool = True) -> None:
        self.stats.floor = floor_num
        self.floor = DungeonFloor(floor_num=floor_num, seed=self.base_seed)
        self._enter_room(self.floor.start_coord, entry_dir=None)
        self.audio.start_music(((floor_num - 1) % 3) + 1)
        self.show_banner(f"Этаж {floor_num}: {self.floor.biome.name_ru}", duration=3.0)
        if save_checkpoint:
            self._save_floor_checkpoint()

    def _enter_room(self, coord: tuple[int, int], entry_dir: str | None = None) -> None:
        assert self.floor is not None and self.player is not None
        room = self.floor.rooms[coord]
        self.current_room = room
        self.floor.neighbors_discovered(coord)
        self.enemies.clear()
        self.projectiles.clear()
        self.melee_arcs.clear()
        self.particles.clear()
        self.float_text.clear()
        self.active_boss = None
        self.wave_delay_timer = 0.0
        self.player.on_enter_room()

        if entry_dir in ("N", "S", "W", "E"):
            self.player.x, self.player.y = room.grid.door_center(entry_dir)
        else:
            self.player.x, self.player.y = ROOM_PIXEL_W / 2, ROOM_PIXEL_H / 2

        self.camera.snap_to(self.player.x, self.player.y)

        room_titles = {
            RoomType.START: "Зал Входа",
            RoomType.TREASURE: "Сокровищница Эха",
            RoomType.SHOP: "Лавка Странствующего Торговца",
            RoomType.SHRINE: "Алтарь Крови",
            RoomType.BOSS: f"ЛОГОВО БОССА — {Boss.BOSS_SPECS[self.floor.biome.boss_id]['name_ru']}",
            RoomType.COMBAT: "Зал Испытаний",
        }
        self.show_banner(room_titles[room.room_type], duration=2.2)

    def _spawn_room_wave(self, room: RoomData) -> None:
        assert self.floor is not None and self.player is not None
        room.wave_index += 1
        if room.room_type == RoomType.BOSS:
            boss = Boss(
                boss_id=self.floor.biome.boss_id,
                x=ROOM_PIXEL_W / 2,
                y=ROOM_PIXEL_H / 2,
                floor_num=self.floor.floor_num,
                loop_level=self.stats.loop_level,
            )
            self.active_boss = boss
            self.enemies.append(boss)
            self.audio.play("boss_roar")
            self.camera.add_trauma(0.45)
            return

        count = min(9, 3 + room.wave_index + self.floor.floor_num + self.stats.loop_level)
        pool = self.floor.biome.enemy_pool
        safe_tiles = [
            t
            for t in room.spawn_tiles
            if math.hypot(
                (t[0] + 0.5) * TILE_SIZE - self.player.x,
                (t[1] + 0.5) * TILE_SIZE - self.player.y,
            )
            > 165.0
        ]
        if not safe_tiles:
            safe_tiles = list(room.spawn_tiles)
        for _ in range(count):
            tx, ty = random.choice(safe_tiles)
            px, py = room.grid.tile_center(tx, ty)
            etype = random.choice(pool)
            self.enemies.append(
                Enemy(etype, px, py, floor_num=self.floor.floor_num, loop_level=self.stats.loop_level)
            )
            self.particles.burst(px, py, self.floor.biome.accent, count=8)

    def _build_enemy_callbacks(self, room: RoomData) -> dict[str, Any]:
        assert self.player is not None and self.floor is not None

        def on_bomber_explode(bomber: Enemy) -> None:
            self.audio.play("explode")
            self.camera.add_trauma(0.36)
            self.particles.add_shockwave(bomber.x, bomber.y, 96.0, (168, 246, 86), duration=0.32, width=6)
            self.particles.burst(bomber.x, bomber.y, (132, 236, 72), count=24, speed_range=(80, 260))
            room.hazards.append(
                GroundHazard(
                    x=bomber.x,
                    y=bomber.y,
                    radius=46.0,
                    kind="acid",
                    damage_per_sec=14.0,
                    duration=6.0,
                    color=(98, 236, 86),
                )
            )
            if math.hypot(self.player.x - bomber.x, self.player.y - bomber.y) <= 92.0:
                res = self.player.take_hit(bomber.contact_damage)
                if res == "damaged":
                    self.audio.play("player_hurt")
                    self.float_text.spawn(self.player.x, self.player.y - 20, f"-{int(bomber.contact_damage)}", UI_CRIMSON)

        def on_boss_phase(boss: Boss) -> None:
            self.audio.play("boss_roar")
            self.camera.add_trauma(0.55)
            self.show_banner(f"{boss.name_ru}: ФАЗА {boss.phase}!", duration=2.4)

        def on_boss_slam(boss: Boss, radius: float) -> None:
            self.audio.play("explode")
            self.camera.add_trauma(0.45)
            if math.hypot(self.player.x - boss.x, self.player.y - boss.y) <= radius:
                res = self.player.take_hit(boss.contact_damage * 1.1)
                if res == "damaged":
                    self.audio.play("player_hurt")
                    self.float_text.spawn(self.player.x, self.player.y - 20, "УДАР!", UI_CRIMSON)

        def on_boss_pools(boss: Boss, count: int) -> None:
            for _ in range(count):
                px = random.uniform(140.0, ROOM_PIXEL_W - 140.0)
                py = random.uniform(140.0, ROOM_PIXEL_H - 140.0)
                room.hazards.append(
                    GroundHazard(
                        x=px,
                        y=py,
                        radius=48.0,
                        kind="acid",
                        damage_per_sec=16.0,
                        duration=8.0,
                        color=(96, 238, 108),
                    )
                )

        def on_summon(etype: str, x: float, y: float) -> None:
            nx, ny, _ = room.grid.resolve_circle_collision(x, y, 14.0)
            self.enemies.append(Enemy(etype, nx, ny, floor_num=self.floor.floor_num, loop_level=self.stats.loop_level))
            self.particles.burst(nx, ny, UI_ACCENT, count=12)

        return {
            "spawn_projectile": self.projectiles.append,
            "explode_bomber": on_bomber_explode,
            "boss_phase_shift": on_boss_phase,
            "boss_slam": on_boss_slam,
            "spawn_boss_pools": on_boss_pools,
            "summon_minion": on_summon,
            "get_enemies": lambda: self.enemies,
        }

    def _handle_interaction(self, room: RoomData) -> str | None:
        assert self.player is not None and self.floor is not None
        nearest: Interactable | None = None
        best_d = 1e9
        for obj in room.interactables:
            if obj.used:
                continue
            if obj.kind == "shop" and obj.data["offer"].sold:
                continue
            d = obj.distance_to(self.player.x, self.player.y)
            if d <= obj.interact_radius and d < best_d:
                best_d = d
                nearest = obj

        if nearest is None:
            return None

        if nearest.kind == "chest_relic":
            nearest.used = True
            rkey = random_relic_key(random, set(self.player.relics.keys()))
            self.player.add_relic(rkey)
            rspec = RELICS[rkey]
            self.audio.play("unlock")
            self.particles.add_shockwave(nearest.x, nearest.y, 110.0, rspec.color, duration=0.4)
            self.particles.burst(nearest.x, nearest.y, rspec.color, count=24)
            self.show_banner(f"Реликвия: {rspec.name_ru} — {rspec.description_ru}", duration=3.5)
            return "Реликвия получена!"

        if nearest.kind == "chest_gold":
            nearest.used = True
            self.audio.play("unlock")
            self.particles.burst(nearest.x, nearest.y, UI_GOLD, count=22)
            for _ in range(5):
                room.floor_drops.append(
                    Pickup(
                        nearest.x + random.uniform(-16, 16),
                        nearest.y + random.uniform(-16, 16),
                        "coin",
                        value=random.randint(4, 9),
                    )
                )
            room.floor_drops.append(Pickup(nearest.x, nearest.y, "heart", value=20))
            return "Сокровища собраны!"

        if nearest.kind == "shrine":
            cost_hp = int(self.player.max_hp * 0.20)
            if self.player.hp <= cost_hp + 5:
                self.float_text.spawn(nearest.x, nearest.y - 24, "Слишком мало HP!", UI_CRIMSON)
                return "Недостаточно здоровья для жертвы"
            nearest.used = True
            self.player.hp -= cost_hp
            rkey = random_relic_key(random, set(self.player.relics.keys()))
            self.player.add_relic(rkey)
            rspec = RELICS[rkey]
            self.audio.play("boss_roar")
            self.camera.add_trauma(0.30)
            self.particles.add_shockwave(nearest.x, nearest.y, 130.0, UI_CRIMSON, duration=0.4)
            self.show_banner(f"Жертва Алтаря: получена «{rspec.name_ru}»!", duration=3.5)
            return None

        if nearest.kind == "shop":
            offer = nearest.data["offer"]
            if self.player.coins < offer.price:
                self.float_text.spawn(nearest.x, nearest.y - 24, f"Нужно {offer.price} зол.", UI_CRIMSON)
                return f"Недостаточно золота ({self.player.coins}/{offer.price})"
            self.player.coins -= offer.price
            offer.sold = True
            self.audio.play("coin")
            if offer.kind == "potion":
                self.player.potions += 1
                self.float_text.spawn(nearest.x, nearest.y - 22, "+1 Зелье", UI_GREEN)
            elif offer.kind == "relic":
                self.player.add_relic(offer.ref_key)
                self.show_banner(f"Куплена реликвия: {offer.name_ru}", duration=2.8)
            elif offer.kind == "weapon":
                self.player.add_weapon(offer.ref_key)
                self.show_banner(f"Получено оружие: {offer.name_ru}", duration=2.8)
            elif offer.kind == "max_hp":
                self.player.max_hp += 20.0
                self.player.hp = self.player.max_hp
                self.show_banner("Макс. здоровье увеличено и восстановлено!", duration=2.6)
            return None

        if nearest.kind == "portal":
            self.audio.play("portal")
            if self.stats.floor % 3 == 0 and self.stats.loop_level == 0:
                self._trigger_end(victory=True)
            else:
                self._load_floor(self.stats.floor + 1, save_checkpoint=True)
            return None

        return None

    def _current_interact_hint(self, room: RoomData) -> str | None:
        assert self.player is not None
        for obj in room.interactables:
            if obj.used:
                continue
            if obj.distance_to(self.player.x, self.player.y) > obj.interact_radius:
                continue
            if obj.kind == "shop":
                offer = obj.data["offer"]
                if offer.sold:
                    continue
                return f"[E] Купить: {offer.name_ru} — {offer.price} зол. ({offer.desc_ru})"
            if obj.kind == "portal":
                return (
                    "[E] Войти в Портал Бездны (Следующий этаж)"
                    if self.stats.floor % 3 != 0 or self.stats.loop_level > 0
                    else "[E] Войти в Портал Короны Эха (Завершить забег победой!)"
                )
            return f"[E] {obj.label_ru}"
        return None

    def _trigger_end(self, victory: bool) -> None:
        self.stats.victory = victory
        if not self._end_recorded:
            self.save.record_run_end(
                victory=victory,
                class_key=self.stats.class_key,
                floor=self.stats.floor,
                kills=self.stats.kills,
                score=self.stats.score,
                duration_sec=self.stats.duration_sec,
                shards_earned=self.stats.bonus_shards,
            )
            self._end_recorded = True
        self.audio.stop_music()
        self.state = GameState.VICTORY if victory else GameState.GAME_OVER

    def _check_door_transition(self, room: RoomData) -> None:
        if room.locked or not room.doors:
            return
        px, py = self.player.x, self.player.y
        threshold = TILE_SIZE * 0.45
        direction: str | None = None
        if py <= threshold and "N" in room.doors:
            direction = "N"
        elif py >= ROOM_PIXEL_H - threshold and "S" in room.doors:
            direction = "S"
        elif px <= threshold and "W" in room.doors:
            direction = "W"
        elif px >= ROOM_PIXEL_W - threshold and "E" in room.doors:
            direction = "E"

        if direction is None:
            return
        opposite = {"N": "S", "S": "N", "E": "W", "W": "E"}[direction]
        self._enter_room(room.doors[direction], entry_dir=opposite)

    def _update_playing(self, dt: float) -> None:
        assert self.player is not None and self.current_room is not None and self.floor is not None
        self.stats.duration_sec += dt
        self.banner_timer = max(0.0, self.banner_timer - dt)
        self.fire_trail_cd = max(0.0, self.fire_trail_cd - dt)

        if self.inp.key_pressed(pygame.K_ESCAPE) or self.inp.key_pressed(pygame.K_p):
            self.show_big_map = False
            self.state = GameState.PAUSED
            return
        if self.inp.key_pressed(pygame.K_TAB):
            self.show_big_map = not self.show_big_map
        if self.inp.key_pressed(pygame.K_m):
            self.audio.toggle_mute()
            self.save.data["settings"]["muted"] = self.audio.muted
            self.save.save()

        if self.hitstop_timer > 0.0:
            self.hitstop_timer -= dt
            self.camera.update(self.player.x, self.player.y, self.inp.mouse_pos, dt, (ROOM_PIXEL_W, ROOM_PIXEL_H))
            return

        world_mouse = self.camera.screen_to_world(*self.inp.mouse_pos)
        room = self.current_room

        p_events = self.player.update(dt, self.inp, room.grid, world_mouse, self.particles, self.sprites)
        if p_events.get("fire_trail_drop") and self.fire_trail_cd <= 0.0:
            self.fire_trail_cd = 0.07
            room.hazards.append(
                GroundHazard(
                    x=self.player.x,
                    y=self.player.y,
                    radius=34.0,
                    kind="fire",
                    damage_per_sec=16.0 * self.player.effective_damage_mult(),
                    duration=3.2,
                    color=(255, 118, 48),
                )
            )
        if p_events.get("used_potion"):
            self.audio.play("heal")
            self.float_text.spawn(self.player.x, self.player.y - 24, f"+{int(p_events['healed'])} HP", UI_GREEN)
        if p_events.get("dash_started"):
            self.audio.play("dash")
        if p_events.get("wants_attack"):
            payload = self.player.build_attack_payload()
            hs = self.combat.perform_player_attack(
                self.player, payload, room, self.projectiles, self.melee_arcs, self.enemies, self.float_text, self.stats
            )
            self.hitstop_timer = max(self.hitstop_timer, hs)
        if p_events.get("wants_skill"):
            payloads = self.player.cast_active_skill(world_mouse, room.grid, self.particles, self.sprites)
            self.combat.resolve_skill_payloads(
                self.player, payloads, room, self.projectiles, self.enemies, self.float_text, self.stats
            )
        if p_events.get("interact"):
            self._handle_interaction(room)
            if self.current_room is not room or self.state != GameState.PLAYING:
                return

        self._check_door_transition(room)
        if self.current_room is not room:
            return

        if room.room_type in (RoomType.COMBAT, RoomType.BOSS) and not room.cleared:
            if not room.locked:
                tx, ty = room.grid.pixel_to_tile(self.player.x, self.player.y)
                if 3 <= tx <= ROOM_TILES_W - 4 and 3 <= ty <= ROOM_TILES_H - 4:
                    room.locked = True
                    room.grid.doors_locked = True
                    self._spawn_room_wave(room)
            else:
                alive_enemies = [e for e in self.enemies if e.alive]
                if not alive_enemies:
                    if room.wave_index < room.max_waves:
                        self.wave_delay_timer += dt
                        if self.wave_delay_timer >= 0.65:
                            self.wave_delay_timer = 0.0
                            self._spawn_room_wave(room)
                    else:
                        room.locked = False
                        room.grid.doors_locked = False
                        room.cleared = True
                        self.stats.rooms_cleared += 1
                        self.player.restore_mana(18.0)
                        self.audio.play("unlock")
                        self.particles.add_shockwave(self.player.x, self.player.y, 90.0, UI_ACCENT, duration=0.35)
                        if room.room_type == RoomType.BOSS:
                            self.stats.bosses_defeated += 1
                            room.interactables.append(
                                Interactable(
                                    x=ROOM_PIXEL_W / 2,
                                    y=ROOM_PIXEL_H / 2,
                                    kind="portal",
                                    label_ru="Портал на следующий этаж",
                                    color=UI_ACCENT,
                                )
                            )
                            room.interactables.append(
                                Interactable(
                                    x=ROOM_PIXEL_W / 2 + 95,
                                    y=ROOM_PIXEL_H / 2,
                                    kind="chest_relic",
                                    label_ru="Королевский Сундук Реликвии",
                                    color=UI_GOLD,
                                )
                            )
                            self.show_banner("БОСС ПОВЕРЖЕН! Открыт портал вглубь Бездны!", duration=3.5)

        callbacks = self._build_enemy_callbacks(room)
        for enemy in list(self.enemies):
            if enemy.alive:
                enemy.update(dt, self.player, room.grid, self.enemies, self.particles, self.sprites, callbacks)
        self.enemies = [e for e in self.enemies if e.alive]
        if self.active_boss and not self.active_boss.alive:
            self.active_boss = None

        hs = self.combat.update_projectiles(dt, self.player, room, self.projectiles, self.enemies, self.float_text, self.stats)
        self.hitstop_timer = max(self.hitstop_timer, hs)
        self.projectiles = [p for p in self.projectiles if p.alive]
        self.melee_arcs = [a for a in self.melee_arcs if a.update(dt)]
        self.combat.update_hazards_and_contacts(dt, self.player, room, self.enemies, self.float_text)

        mag_mult = self.player.effective_magnet_mult()
        for drop in room.floor_drops:
            if not drop.alive:
                continue
            drop.update(dt, self.player, mag_mult)
            if math.hypot(drop.x - self.player.x, drop.y - self.player.y) <= self.player.radius + 14.0:
                drop.alive = False
                if drop.kind == "coin":
                    self.player.coins += int(drop.value)
                    self.audio.play("coin")
                elif drop.kind == "shard":
                    self.player.shards_collected += int(drop.value)
                    self.audio.play("coin")
                    self.float_text.spawn(drop.x, drop.y - 12, f"+{drop.value} оск.", (182, 132, 255))
                elif drop.kind == "heart":
                    healed = self.player.heal(float(drop.value))
                    self.audio.play("heal")
                    if healed > 0:
                        self.float_text.spawn(self.player.x, self.player.y - 20, f"+{int(healed)} HP", UI_GREEN)
                elif drop.kind == "mana":
                    self.player.restore_mana(float(drop.value))
                    self.float_text.spawn(self.player.x, self.player.y - 20, f"+{int(drop.value)} MP", UI_ACCENT)
        room.floor_drops = [d for d in room.floor_drops if d.alive]

        self.particles.update(dt)
        self.float_text.update(dt)
        self.camera.update(self.player.x, self.player.y, self.inp.mouse_pos, dt, (ROOM_PIXEL_W, ROOM_PIXEL_H))

        if not self.player.alive:
            self._trigger_end(victory=False)

    def _render_room(self, room: RoomData, cam_offset: tuple[int, int]) -> None:
        assert self.floor is not None
        biome = self.floor.biome
        ox, oy = cam_offset
        grid = room.grid

        for ty in range(grid.height):
            py = ty * TILE_SIZE - oy
            for tx in range(grid.width):
                px = tx * TILE_SIZE - ox
                t = grid.tiles[ty][tx]
                if t == TileType.WALL:
                    below = grid.get_tile(tx, ty + 1) != TileType.WALL
                    self.screen.blit(self.sprites.get_wall_tile(biome, below), (px, py))
                else:
                    var = (tx * 7 + ty * 13) % 4
                    self.screen.blit(self.sprites.get_floor_tile(biome, var), (px, py))
                    if t == TileType.CARPET:
                        carpet_col = (
                            (biome.floor_a[0] * 2 + biome.accent[0]) // 3,
                            (biome.floor_a[1] * 2 + biome.accent[1]) // 3,
                            (biome.floor_a[2] * 2 + biome.accent[2]) // 3,
                        )
                        pygame.draw.rect(self.screen, carpet_col, (px, py, TILE_SIZE, TILE_SIZE))
                        pygame.draw.rect(self.screen, biome.accent, (px + 3, py + 3, TILE_SIZE - 6, TILE_SIZE - 6), 1, border_radius=3)
                    elif t == TileType.PILLAR:
                        pygame.draw.rect(self.screen, biome.wall_side, (px + 4, py + 6, TILE_SIZE - 8, TILE_SIZE - 6), border_radius=4)
                        pygame.draw.rect(self.screen, biome.wall_top, (px + 6, py + 4, TILE_SIZE - 12, TILE_SIZE - 14), border_radius=4)
                        pygame.draw.rect(self.screen, biome.accent, (px + 10, py + 8, TILE_SIZE - 20, 4), border_radius=2)
                    elif t == TileType.CRATE:
                        crate = grid.crates.get((tx, ty))
                        if crate and not crate.broken:
                            pygame.draw.rect(self.screen, (132, 92, 54), (px + 6, py + 6, TILE_SIZE - 12, TILE_SIZE - 12), border_radius=4)
                            pygame.draw.rect(self.screen, (192, 148, 92), (px + 6, py + 6, TILE_SIZE - 12, TILE_SIZE - 12), 2, border_radius=4)
                            pygame.draw.line(self.screen, (92, 62, 34), (px + 8, py + 8), (px + TILE_SIZE - 8, py + TILE_SIZE - 8), 2)
                    elif t == TileType.SPIKES:
                        for sx_i in (10, 20, 30):
                            for sy_i in (12, 26):
                                pts = [(px + sx_i, py + sy_i - 6), (px + sx_i - 5, py + sy_i + 5), (px + sx_i + 5, py + sy_i + 5)]
                                pygame.draw.polygon(self.screen, (186, 194, 212), pts)

        if room.locked:
            bar_col = (248, 72, 102)
            if "N" in room.doors:
                pygame.draw.rect(self.screen, bar_col, (11 * TILE_SIZE - ox, -oy, 3 * TILE_SIZE, 10))
            if "S" in room.doors:
                pygame.draw.rect(self.screen, bar_col, (11 * TILE_SIZE - ox, ROOM_PIXEL_H - 10 - oy, 3 * TILE_SIZE, 10))
            if "W" in room.doors:
                pygame.draw.rect(self.screen, bar_col, (-ox, 7 * TILE_SIZE - oy, 10, 3 * TILE_SIZE))
            if "E" in room.doors:
                pygame.draw.rect(self.screen, bar_col, (ROOM_PIXEL_W - 10 - ox, 7 * TILE_SIZE - oy, 10, 3 * TILE_SIZE))
        else:
            for d_dir in room.doors:
                dcx, dcy = grid.door_center(d_dir)
                pygame.draw.circle(
                    self.screen,
                    biome.accent,
                    (int(dcx) - ox, int(dcy) - oy),
                    5 + int(math.sin(self.time_s * 5.0) * 1.5),
                )

        for hz in room.hazards:
            hz.render(self.screen, cam_offset, self.time_s)

        for torch in room.torches:
            torch.render(self.screen, cam_offset, self.time_s)
        for obj in room.interactables:
            obj.render(self.screen, cam_offset, self.time_s)
        for drop in room.floor_drops:
            drop.render(self.screen, cam_offset)

        draw_list: list[tuple[float, Any]] = []
        if self.player:
            draw_list.append((self.player.y, ("player", self.player)))
        for e in self.enemies:
            draw_list.append((e.y, ("enemy", e)))
        draw_list.sort(key=lambda item: item[0])

        for _, (kind, actor) in draw_list:
            if kind == "player":
                actor.render(self.screen, cam_offset, self.sprites)
            else:
                actor.render(self.screen, cam_offset, self.sprites)

        for arc in self.melee_arcs:
            arc.render(self.screen, cam_offset)
        for proj in self.projectiles:
            proj.render(self.screen, cam_offset)

        self.particles.render(self.screen, cam_offset)

        lights: list[tuple[float, float, int, tuple[int, int, int], bool]] = []
        if self.player:
            lights.append((self.player.x, self.player.y, 265, self.player.cls.accent, True))
        for torch in room.torches:
            lights.append((torch.x, torch.y, torch.current_radius(self.time_s), torch.color, True))
        for proj in self.projectiles:
            lights.append((proj.x, proj.y, 82, proj.color, True))
        for hz in room.hazards:
            if hz.kind in ("fire", "lava"):
                lights.append((hz.x, hz.y, int(hz.radius * 2.1), hz.color, True))
        for obj in room.interactables:
            if obj.kind == "portal":
                lights.append((obj.x, obj.y, 240, UI_ACCENT, True))
            elif obj.kind in ("chest_relic", "shrine") and not obj.used:
                lights.append((obj.x, obj.y, 130, obj.color, True))
        for e in self.enemies:
            if isinstance(e, Boss):
                lights.append((e.x, e.y, 220, e.color, True))

        self.lighting.render(self.screen, cam_offset, biome, lights)

        self.float_text.render(self.screen, cam_offset)

    def _render_playing(self) -> None:
        assert self.player is not None and self.current_room is not None and self.floor is not None
        self.screen.fill((10, 12, 18))
        cam_offset = self.camera.offset
        self._render_room(self.current_room, cam_offset)

        banner_alpha = min(1.0, self.banner_timer) if self.banner_timer > 0.0 else 0.0
        hint = self._current_interact_hint(self.current_room)
        self.hud.render(
            self.screen,
            self.player,
            self.floor,
            self.current_room,
            self.active_boss,
            self.stats,
            hint,
            self.banner_text,
            banner_alpha,
            show_big_map=self.show_big_map,
        )

        mx, my = self.inp.mouse_pos
        pygame.draw.circle(self.screen, UI_ACCENT, (mx, my), 9, 2)
        pygame.draw.circle(self.screen, WHITE, (mx, my), 2)

    def step(self, dt: float) -> None:
        dt = min(DT_CAP, max(0.001, dt))
        self.time_s += dt
        self.screens.update_bg(dt)

        self.inp.begin_frame()
        for event in pygame.event.get():
            self.inp.process_event(event)
        if self.inp.quit_requested:
            self.running = False
            return

        clicked_left = self.inp.mouse_clicked(1)

        if self.state == GameState.MENU:
            act = self.screens.handle_menu(self.screen, self.save.data, self.inp.mouse_pos, clicked_left)
            if act == "continue":
                self.audio.play("click")
                self.continue_saved_run()
            elif act == "new_run":
                self.audio.play("click")
                self.state = GameState.CLASS_SELECT
            elif act == "meta_shop":
                self.audio.play("click")
                self.state = GameState.META_SHOP
            elif act == "toggle_mute":
                self.audio.toggle_mute()
                self.save.data["settings"]["muted"] = self.audio.muted
                self.save.save()
            elif act == "quit":
                self.running = False

        elif self.state == GameState.CLASS_SELECT:
            act = self.screens.handle_class_select(self.screen, self.inp.mouse_pos, clicked_left)
            if act == "back":
                self.audio.play("click")
                self.state = GameState.MENU
            elif act and act.startswith("pick:"):
                self.audio.play("unlock")
                self.start_new_run(act.split(":", 1)[1])

        elif self.state == GameState.META_SHOP:
            act = self.screens.handle_meta_shop(self.screen, self.save, self.inp.mouse_pos, clicked_left)
            if act == "back":
                self.audio.play("click")
                self.state = GameState.MENU
            elif act == "bought":
                self.audio.play("unlock")

        elif self.state == GameState.PLAYING:
            self._update_playing(dt)
            if self.state in (GameState.PLAYING, GameState.PAUSED, GameState.GAME_OVER, GameState.VICTORY):
                self._render_playing()

        elif self.state == GameState.PAUSED:
            self._render_playing()
            act = self.screens.handle_pause(self.screen, self.audio.muted, self.inp.mouse_pos, clicked_left)
            if act == "resume" or self.inp.key_pressed(pygame.K_ESCAPE):
                self.audio.play("click")
                self.state = GameState.PLAYING
            elif act == "mute":
                self.audio.toggle_mute()
                self.save.data["settings"]["muted"] = self.audio.muted
                self.save.save()
            elif act == "menu":
                self.audio.play("click")
                self._save_floor_checkpoint()
                self.audio.stop_music()
                self.state = GameState.MENU

        elif self.state in (GameState.GAME_OVER, GameState.VICTORY):
            self._render_playing()
            act = self.screens.handle_end_run(
                self.screen,
                self.state == GameState.VICTORY,
                self.stats,
                int(self.save.data["echo_shards"]),
                self.inp.mouse_pos,
                clicked_left,
            )
            if act == "retry":
                self.audio.play("click")
                self.start_new_run(self.stats.class_key)
            elif act == "endless":
                self.audio.play("portal")
                self.stats.loop_level += 1
                self._end_recorded = False
                self._load_floor(self.stats.floor + 1, save_checkpoint=True)
                self.state = GameState.PLAYING
            elif act == "menu":
                self.audio.play("click")
                self.state = GameState.MENU

        self.inp.end_frame(dt)

    def run(self) -> None:
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
            self.step(dt)
            if not self.headless:
                pygame.display.flip()
        self.audio.stop_music()
        pygame.quit()