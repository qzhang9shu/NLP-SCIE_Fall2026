"""内置分纲词单单测：文件存在、可读、每行一个单词。"""
from __future__ import annotations

import config

EXPECTED = ["cet4", "cet6", "kaoyan", "ielts", "toefl", "gre"]


def test_wordlists_dir_exists():
    assert config.WORDLISTS_DIR.exists()
    assert config.WORDLISTS_DIR.is_dir()


def test_all_six_wordlists_present():
    names = {p.stem for p in config.WORDLISTS_DIR.glob("*.txt")}
    assert names == set(EXPECTED)


def test_wordlists_are_nonempty_lowercase_words():
    for name in EXPECTED:
        path = config.WORDLISTS_DIR / f"{name}.txt"
        words = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(words) > 0, f"{name} 词单为空"
        for w in words:
            # 每行一个词，无空格、全小写
            assert " " not in w
            assert w == w.lower()
            assert w.isalpha() or "-" in w
