"""下载 ECDICT（stardict 版）并转成 data/ecdict.db。

数据来源：ECDICT —— https://github.com/skywind3000/ECDICT
License：MIT（词典数据可自由使用，详见项目 LICENSE）。

支持断点续传（HTTP Range）与结构校验（word 列 + 词条数）。

用法：
    python tools/fetch_ecdict.py
    python tools/fetch_ecdict.py --url <zip_url> --out <ecdict.db 路径>
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path

# 允许从项目根目录导入 config（脚本位于 tools/ 下）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

import config  # noqa: E402

DEFAULT_URL = (
    "https://github.com/skywind3000/ECDICT/releases/download/"
    "1.0.28/ecdict-stardict-28.zip"
)

CHUNK_SIZE = 1024 * 1024  # 1 MiB
MIN_ENTRIES = 100_000  # 校验：词条数下限


def _download(url: str, dest: Path) -> int:
    """带断点续传的下载，返回最终字节数。"""
    headers: dict[str, str] = {}
    downloaded = dest.stat().st_size if dest.exists() else 0
    if downloaded:
        headers["Range"] = f"bytes={downloaded}-"

    with requests.get(url, stream=True, headers=headers, timeout=30) as resp:
        if resp.status_code == 416:
            print(f"已下载完成（{downloaded} 字节），跳过下载")
            return downloaded
        if resp.status_code == 206:
            mode = "ab"
        elif resp.status_code == 200:
            mode = "wb"
            downloaded = 0
        else:
            resp.raise_for_status()

        total = int(resp.headers.get("Content-Length", 0))
        done = downloaded
        with open(dest, mode) as f:
            for chunk in resp.iter_content(CHUNK_SIZE):
                if not chunk:
                    continue
                f.write(chunk)
                done += len(chunk)
                if total:
                    pct = done * 100 // (total + downloaded)
                    print(f"\r下载中 {done}/{total + downloaded} ({pct}%)", end="")
        print()
    return dest.stat().st_size


def _extract_stardict_db(zip_path: Path, out_dir: Path) -> Path:
    with zipfile.ZipFile(zip_path) as zf:
        candidates = [n for n in zf.namelist() if n.endswith("stardict.db")]
        if not candidates:
            raise RuntimeError("压缩包中未找到 stardict.db")
        zf.extract(candidates[0], out_dir)
        return out_dir / candidates[0]


def build_ecdict(stardict_db: Path, ecdict_db: Path) -> int:
    """把 ECDICT stardict.db 复制为 ecdict.db，校验结构并建 word 索引。"""
    conn = sqlite3.connect(str(stardict_db))
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(stardict)").fetchall()]
        count = conn.execute("SELECT COUNT(*) FROM stardict").fetchone()[0]
    finally:
        conn.close()

    if "word" not in cols:
        raise RuntimeError(f"stardict.db 缺少 word 列，实际列：{cols}")
    if count < MIN_ENTRIES:
        raise RuntimeError(f"词条数 {count} 少于 {MIN_ENTRIES}，数据可能不完整")

    ecdict_db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stardict_db, ecdict_db)

    conn = sqlite3.connect(str(ecdict_db))
    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_word ON stardict(word)")
        conn.commit()
    finally:
        conn.close()
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="下载并构建 ECDICT 离线词典")
    parser.add_argument("--url", default=DEFAULT_URL, help="ECDICT stardict zip 地址")
    parser.add_argument("--out", default=str(config.ECDICT_DB_PATH), help="输出 ecdict.db 路径")
    args = parser.parse_args(argv)

    config.ensure_directories()
    out = Path(args.out)
    tmp_zip = out.with_suffix(".zip.part")

    try:
        print(f"下载：{args.url}")
        _download(args.url, tmp_zip)

        work = out.parent / "_ecdict_extract"
        work.mkdir(parents=True, exist_ok=True)
        stardict_db = _extract_stardict_db(tmp_zip, work)

        count = build_ecdict(stardict_db, out)
        print(f"完成：{out}（{count} 条词条，已建 word 索引）")
    finally:
        if tmp_zip.exists():
            tmp_zip.unlink()
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
