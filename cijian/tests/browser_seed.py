"""Seed a disposable database for the optional next-day browser test."""
import argparse
from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3

from engine import Engine


def seed(path):
    if path.exists():
        raise FileExistsError("Pass a fresh disposable database path.")
    book = Path(__file__).resolve().parents[1] / "data" / "book.json"
    engine = Engine(path, book, today=lambda: date.today() - timedelta(days=1))
    engine.set_goal(3)
    for _ in range(9):
        state = engine.session("learn")
        token = state["question"]["token"]
        with closing(sqlite3.connect(path)) as connection:
            [item] = connection.execute("SELECT item FROM questions WHERE token=?", (token,)).fetchone()
        engine.answer(token, json.loads(item)["correct"])
    Engine(path, book).set_goal(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    seed(parser.parse_args().database)

