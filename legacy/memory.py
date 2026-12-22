
from datetime import date, timedelta


def calculate_next_review(is_correct, consecutive_correct):
    """
    根据答题结果计算下次复习日期。
    """

    if not is_correct:
        return date.today() + timedelta(days=1)

    intervals = {
        1: 1,
        2: 3,
        3: 7
    }

    days = intervals.get(consecutive_correct, 14)

    return date.today() + timedelta(days=days)


def get_review_priority(wrong_count, correct_count):
    """
    计算单词的薄弱程度。
    分数越高，复习优先级越高。
    """

    return wrong_count * 2 - correct_count * 0.5
