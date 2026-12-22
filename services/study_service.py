"""学习会话编排：今日队列、判分（SM-2）、选项生成。"""
from __future__ import annotations

import random
from datetime import date

from core import memory_store, study_log_repo, word_repo
from core.forgetting import INITIAL_STABILITY
from core.forgetting import risk as forgetting_risk
from core.forgetting import update_stability
from core.models import StudyLog, Word
from core.scheduler import sm2_next_review
from core.settings_repo import load_settings


def _today_iso() -> str:
    return date.today().isoformat()


def _days_since(date_str: str, today: date) -> int:
    """距 date_str 的天数；空/非法返回 0。"""
    if not date_str:
        return 0
    try:
        return max(0, (today - date.fromisoformat(date_str)).days)
    except ValueError:
        return 0


class StudyService:
    """学习会话编排。"""

    def today_queue(self, order: str | None = None) -> list[Word]:
        """今日队列：到期复习词（风险降序）+ 新词（按每日目标，顺序/乱序）。"""
        today = date.today()
        today_str = today.isoformat()
        settings = load_settings()
        order = order or settings.order_mode or "review_first"

        words = word_repo.get_all()
        due = [
            w
            for w in words
            if w.review_count > 0 and w.next_review and w.next_review <= today_str
        ]
        new_words = [w for w in words if w.review_count == 0]

        if order == "random":
            # 伪随机：以日期为种子，保证一天内顺序稳定，跨天变化
            random.Random(f"words-{today_str}").shuffle(new_words)

        due.sort(key=lambda w: self._risk(w, today), reverse=True)
        return due + new_words[: settings.daily_goal_new]

    def is_forgotten(self, word: Word) -> bool:
        """是否「过去遗忘」：答错过，或记忆等级为 weak/learning。"""
        if word.wrong_count > 0:
            return True
        mem = memory_store.get_word_memory(word.word)
        return bool(mem and mem.get("mastery_level") in ("weak", "learning"))

    def review_mode(self, user_mode: str, word: Word) -> str:
        """复习题模式：过去遗忘的词自动用挖空（cloze），其余按用户所选。"""
        if self.is_forgotten(word):
            return "cloze"
        return user_mode

    def grade(self, word: str, mode: str, quality: int) -> dict:
        """判分：按 q 更新 words（SM-2 调度）并写 study_logs。"""
        if not 0 <= quality <= 5:
            raise ValueError(f"quality 必须在 0~5 之间，实际 {quality}")

        w = word_repo.get_by_word(word)
        if w is None:
            raise KeyError(f"单词不存在：{word}")

        today = date.today()
        interval_before = w.interval_days
        elapsed = _days_since(w.last_review, today)

        new_ef, new_interval, new_reps, next_date = sm2_next_review(
            w.ef, w.interval_days, w.repetitions, quality, today
        )
        stability = update_stability(
            w.stability if w.stability is not None else INITIAL_STABILITY,
            quality,
        )
        remembered = 1 if quality >= 3 else 0

        w.ef = new_ef
        w.interval_days = new_interval
        w.repetitions = new_reps
        w.stability = stability
        w.review_count += 1
        if quality >= 3:
            w.correct_count += 1
        else:
            w.wrong_count += 1
        w.last_review = today.isoformat()
        w.next_review = next_date.isoformat()
        w.mastered = 1 if new_reps >= 3 else 0
        word_repo.update(w)

        study_log_repo.create(
            StudyLog(
                word=word,
                mode=mode,
                quality=quality,
                interval_before=interval_before,
                elapsed_days=elapsed,
                remembered=remembered,
            )
        )

        return {
            "word": word,
            "mode": mode,
            "quality": quality,
            "remembered": remembered,
            "next_review": next_date.isoformat(),
            "interval_days": new_interval,
            "repetitions": new_reps,
            "ef": round(new_ef, 4),
        }

    def make_options(self, word: Word, count: int = 4) -> list[str]:
        """生成选择题选项：1 个正确释义 + (count-1) 个干扰释义。"""
        pool = [
            w.meaning
            for w in word_repo.get_all()
            if w.word != word.word and w.meaning and w.meaning != word.meaning
        ]
        distractors = random.sample(pool, min(count - 1, len(pool)))
        options = [word.meaning] + list(distractors)
        random.shuffle(options)
        return options

    def _risk(self, w: Word, today: date) -> float:
        S = w.stability if w.stability is not None else INITIAL_STABILITY
        elapsed = _days_since(w.last_review, today)
        return forgetting_risk(elapsed, S)
