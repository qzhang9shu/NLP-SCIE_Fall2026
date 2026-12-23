"""有记忆 vs 无记忆：同一批词，两种复习策略的掌握速度对比。

这是课题要求的「效果验证」：不接大模型，纯离线模拟，跑出来的数字可以直接写进报告。

两种策略：
  有记忆：每天只抽「快忘了的词」复习（间隔到了才抽），答对加固、答错打折，
          下一次复习时间跟着记忆强度走 —— 就是主程序里 SM-2 那套思路。
  无记忆：每天随机抽同样数量的词，不管上次什么时候见过、上次答没答对，
          相当于一个每次对话都从零开始的助手。

用法：
    python tools\\experiment_memory.py
    python tools\\experiment_memory.py --days 40 --words 120 --per-day 20
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OUT_DIR = Path(__file__).resolve().parent.parent / "experiment"

MASTERED = 3.0  # 记忆强度到这个数就算掌握


class Card:
    __slots__ = ("name", "strength", "last_day", "hits", "misses")

    def __init__(self, name: str) -> None:
        self.name = name
        self.strength = 1.0
        self.last_day = 0
        self.hits = 0
        self.misses = 0

    @property
    def due_day(self) -> float:
        """按记忆强度算，这个什么时候该再复习一次：记得牢就隔得久。"""
        return self.last_day + max(1, round(0.5 * self.strength))

    def recall_p(self, day: int) -> float:
        """此刻还记得的概率：越久没见越容易忘，强度高的忘得慢。"""
        elapsed = day - self.last_day
        return math.exp(-elapsed / (5.0 * self.strength))

    def answer(self, day: int, rng: random.Random) -> bool:
        hit = rng.random() < self.recall_p(day)
        if hit:
            self.strength = min(5.0, self.strength + 1.0)
            self.hits += 1
        else:
            self.strength = max(0.6, self.strength - 0.5)
            self.misses += 1
        self.last_day = day
        return hit

    @property
    def mastered(self) -> bool:
        return self.strength >= MASTERED


def run(days: int, n_words: int, per_day: int, seed: int = 7):
    rng = random.Random(seed)
    names = [f"w{i:03d}" for i in range(n_words)]

    with_memory = [Card(n) for n in names]
    without = [Card(n) for n in names]

    rows = []
    for day in range(1, days + 1):
        # 有记忆：每天留三分之一给没学过的，剩下的按到期先后、强度从低到高抽
        fresh = [c for c in with_memory if c.hits + c.misses == 0]
        due = [
            c
            for c in with_memory
            if c.hits + c.misses > 0 and c.due_day <= day
        ]
        due.sort(key=lambda c: (c.strength, c.last_day))
        new_num = min(len(fresh), max(1, per_day // 3))
        picked = fresh[:new_num] + due[: per_day - new_num]
        for c in picked:
            c.answer(day, rng)

        # 无记忆：每天随机抽，不看历史
        for c in rng.sample(without, min(per_day, n_words)):
            c.answer(day, rng)

        a = sum(1 for c in with_memory if c.mastered)
        b = sum(1 for c in without if c.mastered)
        rows.append(
            {
                "day": day,
                "with_memory": a,
                "without_memory": b,
                "with_reviews": sum(c.hits + c.misses for c in with_memory),
                "without_reviews": sum(c.hits + c.misses for c in without),
            }
        )

    return rows, with_memory, without


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=40)
    ap.add_argument("--words", type=int, default=120)
    ap.add_argument("--per-day", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-plot", action="store_true")
    args = ap.parse_args()

    rows, a, b = run(args.days, args.words, args.per_day, args.seed)
    OUT_DIR.mkdir(exist_ok=True)

    csv_path = OUT_DIR / "experiment_memory.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    total_a = sum(c.hits + c.misses for c in a)
    total_b = sum(c.hits + c.misses for c in b)
    hit_a = sum(c.hits for c in a) / max(1, total_a)
    hit_b = sum(c.hits for c in b) / max(1, total_b)
    last = rows[-1]

    print(f"词量 {args.words}，每天 {args.per_day} 道，跑 {args.days} 天")
    print(f"{'':14s}{'有记忆':>10s}{'无记忆':>10s}")
    print(f"{'已掌握':14s}{last['with_memory']:>10d}{last['without_memory']:>10d}")
    print(f"{'总复习次数':12s}{total_a:>10d}{total_b:>10d}")
    print(f"{'答对率':14s}{hit_a:>9.1%}{hit_b:>10.1%}")
    print(f"\n明细已写到 {csv_path}")

    if not args.no_plot:
        try:
            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            from matplotlib import font_manager

            # 中文别画成方块
            for name in ("Microsoft YaHei", "SimHei", "DengXian"):
                if any(f.name == name for f in font_manager.fontManager.ttflist):
                    plt.rcParams["font.sans-serif"] = [name]
                    break
            plt.rcParams["axes.unicode_minus"] = False

            days = [r["day"] for r in rows]
            fig, ax = plt.subplots(figsize=(9, 4.6), dpi=160)
            ax.plot(days, [r["with_memory"] for r in rows], lw=2.2, label="有记忆（按遗忘曲线调度）")
            ax.plot(days, [r["without_memory"] for r in rows], lw=2.2, label="无记忆（每天随机抽）")
            ax.set_xlabel("天")
            ax.set_ylabel("已掌握词数")
            ax.set_title("同一批词，两种复习策略的掌握进度")
            ax.grid(alpha=0.25)
            ax.legend(frameon=False)
            fig.tight_layout()
            png = OUT_DIR / "experiment_memory.png"
            fig.savefig(png)
            print(f"曲线已写到 {png}")
        except Exception as exc:  # noqa: BLE001
            print("画图失败（不影响数据）：", exc)


if __name__ == "__main__":
    main()
