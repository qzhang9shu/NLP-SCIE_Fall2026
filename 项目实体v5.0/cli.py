from __future__ import annotations

import argparse
import sys
from pathlib import Path

from campus_agent.agent import ConversationHistory, run_turn
from campus_agent.trace import TraceError, TraceWriter, format_event, replay_events

DEFAULT_TODAY = "2026-12-16"
DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "logs" / "events.jsonl"


def replay(path: str | Path) -> int:
    events = replay_events(path)
    for event in events:
        print(format_event(event))
    print(f"回放完成：{len(events)} 条事件")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="校园智能查询助手 P0 命令行")
    parser.add_argument("question", nargs="?", help="单条问题；省略则进入交互输入")
    parser.add_argument(
        "--today",
        default=DEFAULT_TODAY,
        help="上海日期 YYYY-MM-DD，P0 演示默认 2026-12-16",
    )
    parser.add_argument("--log", default=str(DEFAULT_LOG_PATH), help="脱敏事件记录 JSONL 路径")
    parser.add_argument("--replay", metavar="PATH", help="校验并回放事件记录")
    args = parser.parse_args(argv)

    if args.replay:
        try:
            return replay(args.replay)
        except TraceError as exc:
            print(f"回放失败：{exc}", file=sys.stderr)
            return 2

    writer = TraceWriter(args.log)
    history = ConversationHistory()

    def emit(event: dict) -> None:
        cleaned = writer.handle(event)
        print(format_event(cleaned))

    def ask(question: str) -> None:
        answer = run_turn(question, history, emit, args.today)
        print(f"助手：{answer}")

    if args.question is not None:
        try:
            ask(args.question)
        except TraceError as exc:
            print(f"事件记录校验失败：{exc}", file=sys.stderr)
            return 2
        return 0

    print("校园查询助手 P0 命令行。输入 exit 结束。")
    while True:
        try:
            question = input("你：")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        question = question.strip()
        if not question:
            continue
        if question.lower() in ("exit", "quit") or question == "退出":
            return 0
        try:
            ask(question)
        except TraceError as exc:
            print(f"事件记录校验失败：{exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
