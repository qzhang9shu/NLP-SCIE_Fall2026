"""core.grading 判分单测：多义多性、近义词组、一词多组、近似不放水。"""
from __future__ import annotations

from core.grading import compare


def test_exact_match():
    assert compare("抽象", "adj. 抽象的；深奥的").level == "exact"


def test_multi_pos_both_accepted():
    """一词多性时，任何一个词性的义项都算对。"""
    meaning = "n. 通路；入口\nvt. 访问；存取"
    assert compare("通路", meaning).level == "exact"
    assert compare("访问", meaning).level == "exact"
    assert compare("通道", meaning).level == "synonym"


def test_word_in_several_groups_still_matches():
    """「适合」同时属于「适当」组和「适应」组。

    旧实现只给每个词记一个组号，后定义的组会把前面的覆盖掉，
    导致「适合的」对「适当」判成差一点。这里锁住修复后的行为。
    """
    assert compare("适合的", "adj. 适当的；足够的").level == "synonym"
    assert compare("合适", "adj. 适当的；足够的").level == "synonym"


def test_multi_senses_in_one_answer():
    """一次写两个意思，只要命中一个就算对。"""
    r = compare("摘要，提炼", "n. 摘要；抽象概念\nvt. 提炼；提取")
    assert r.level in ("exact", "synonym")
    assert r.hit


def test_unrelated_is_not_accepted():
    assert compare("高层", "n. 通路；入口\nvt. 访问；存取").level in ("near", "wrong")


def test_one_wrong_char_is_not_exact():
    assert compare("抽像", "adj. 抽象的").level != "exact"


def test_empty_answer_is_wrong():
    assert compare("", "adj. 抽象的").level == "wrong"
    assert compare(None, "adj. 抽象的").level == "wrong"


def test_admire_accepts_worship():
    """admire 写「崇拜」必须算对。

    用户实测踩到过：输入「崇拜」被判定为错。
    「崇拜」和「钦佩」「赞美」都是 admire 的常见译法，
    但三个词的字面完全不重叠，任何字符相似度都救不了，
    只能靠同义词组把它们连起来。
    """
    meaning = "vt. 赞美；钦佩；爱慕\nvi. 称赞；惊奇"
    assert compare("崇拜", meaning).level == "synonym"
    assert compare("仰慕", meaning).level == "synonym"
    assert compare("佩服", meaning).level == "synonym"
    assert compare("敬佩", meaning).level == "synonym"


def test_imported_cet4_batch_synonyms():
    """导入的那批词，常见同义说法都要认。"""
    assert compare("外表", "n. 表面；外表").level == "exact"
    assert compare("粘贴", "vt. 附上；贴上").level == "synonym"
    assert compare("办法", "n. 方法；途径").level == "synonym"
    assert compare("年刊", "adj. 每年的\nn. 年刊；年鉴").level == "exact"
    assert compare("结余", "n. 平衡；余额").level == "synonym"
