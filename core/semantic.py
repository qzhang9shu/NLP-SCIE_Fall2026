"""基于《同义词词林》扩展版的中文语义相似度。

词林把七万多个词按语义编成一棵树，编码形如 `Aa01A01=`：
前六位逐层收窄（大类 → 中类 → 小类 → 词群 → 原子词群），
第八位是标记：`=` 同义、`#` 同类、`@` 相关。

所以「对付」和「解决」即使一个字都不重合，只要落在同一词群，
就能算出很高的相似度——这是字面匹配（编辑距离、包含关系）做不到的。

数据文件：data/cilin.txt，一行一组，格式「编码 词 词 词」。
文件不存在时本模块静默失效，判分退回原来的字面规则。
"""
from __future__ import annotations

import re
from pathlib import Path

import config

_CODES: dict[str, list[str]] = {}
_GROUPS: dict[str, list[str]] = {}
_LOADED = False
_MTIME: float = -1.0

# 两词编码的公共前缀长度 → 相似度。
# 编码共 8 位，前缀越长说明在树上分叉越晚，语义越近。
_LAYER_SCORE = {
    7: 0.90,   # 同一原子词群，只差标记
    6: 0.72,   # 同一词群下的不同原子词群
    5: 0.50,   # 同一小类
    4: 0.32,   # 同一中类
    3: 0.18,   # 同一大类
    2: 0.08,
}

# 释义里常见的修饰前缀，剥掉再查词林
_PREFIX = ("使", "对", "把", "被", "给", "让", "于", "向", "与")
_TAIL = "的地得了着"
_BRACKET = re.compile(r"[（(][^)）]*[)）]")


def _load() -> None:
    global _CODES, _GROUPS, _LOADED, _MTIME
    path = getattr(config, "CILIN_PATH", None)
    if path is None:
        _LOADED = True
        return
    p = Path(path)
    if not p.exists():
        _LOADED = True
        return
    try:
        mtime = p.stat().st_mtime
    except OSError:
        _LOADED = True
        return
    if _LOADED and mtime == _MTIME:
        return

    codes: dict[str, list[str]] = {}
    groups: dict[str, list[str]] = {}
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) < 3:
                    continue
                code = parts[0]
                bucket = groups.setdefault(code, [])
                for w in parts[1:]:
                    if w and w != "*":
                        codes.setdefault(w, []).append(code)
                        bucket.append(w)
    except OSError:
        codes, groups = {}, {}

    _CODES = codes
    _GROUPS = groups
    _MTIME = mtime
    _LOADED = True


def available() -> bool:
    """词林是否可用（文件在、能读出词条）。"""
    _load()
    return bool(_CODES)


def candidates(text: str) -> list[str]:
    """把一个释义片段拆成几个可能被词林收录的词。"""
    out: list[str] = []

    def push(s: str) -> None:
        s = (s or "").strip()
        if s and s not in out:
            out.append(s)

    raw = (text or "").strip()
    push(raw)
    bare = _BRACKET.sub("", raw).strip()
    push(bare)
    push(bare.rstrip(_TAIL))
    for pre in _PREFIX:
        if bare.startswith(pre) and len(bare) > len(pre) + 1:
            body = bare[len(pre):]
            push(body)
            push(body.rstrip(_TAIL))
    return out


def similar(a: str, b: str) -> float:
    """两个词在词林里的相似度，0 表示查不到或差得远。"""
    _load()
    if not _CODES or not a or not b:
        return 0.0

    best = 0.0
    for ca in _CODES.get(a, ()):
        for cb in _CODES.get(b, ()):
            if ca == cb:
                # 末位 = 同义，-# 同类，@ 相关
                mark = ca[-1]
                v = 1.0 if mark == "=" else (0.82 if mark == "#" else 0.6)
            else:
                n = 0
                for x, y in zip(ca, cb):
                    if x != y:
                        break
                    n += 1
                v = _LAYER_SCORE.get(n, 0.0)
            if v > best:
                best = v
                if best >= 1.0:
                    return 1.0
    return best


def similarity(a: str, b: str) -> float:
    """短语级相似度：各自取候选词，两两比对取最大。"""
    if not a or not b:
        return 0.0
    best = 0.0
    for x in candidates(a):
        for y in candidates(b):
            v = similar(x, y)
            if v > best:
                best = v
                if best >= 1.0:
                    return 1.0
    return best


def stats() -> dict:
    """给设置页看的规模信息。"""
    _load()
    return {
        "available": bool(_CODES),
        "words": len(_CODES),
        "groups": len(_GROUPS),
    }


def synonym_of(word: str, limit: int = 8) -> list[str]:
    """取一个词的同义词（同码且标记为 =）。"""
    _load()
    w = (word or "").strip()
    if not w or w not in _CODES:
        return []
    out: list[str] = []
    for code in _CODES[w]:
        if not code.endswith("="):
            continue
        for other in _GROUPS.get(code, ()):
            if other != w and other not in out:
                out.append(other)
                if len(out) >= limit:
                    return out
    return out
