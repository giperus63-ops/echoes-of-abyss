from __future__ import annotations
import argparse
import sys

def main() -> int:
    parser = argparse.ArgumentParser(description="Эхо Бездны — 2D Action-Roguelite Dungeon Crawler")
    parser.add_argument("--seed", type=int, default=None, help="Фиксированный сид генерации подземелья")
    parser.add_argument("--headless", action="store_true", help="Запуск с dummy-видеодрайвером (для тестов)")
    args = parser.parse_args()
    try:
        import pygame  
    except ModuleNotFoundError:
        print(
            "Ошибка: библиотека 'pygame' не установлена.\n"
            "Установите зависимости командой:\n"
            "    pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 1
    if args.headless:
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    from game.core.game import Game
    game = Game(seed=args.seed, headless=args.headless)
    game.run()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())