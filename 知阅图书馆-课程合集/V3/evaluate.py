"""
自动评测脚本 —— 图书馆座位查询助手 (Agent)
对应课程评价指标：工具选择准确率、意图与必要参数匹配率、异常处理能力。

原理：用离线模式(local_parse_intent)的意图识别作为"被测系统"，
在标注好的测试集上统计工具选择与参数填充是否正确，输出评测报告。
不消耗 API 费用，可重复运行。

用法：
  python evaluate.py            # 输出评测报告到屏幕
  python evaluate.py --json     # 同时导出 evaluate_result.json
"""

import json
import sys
import os

# 复用主程序的意图识别与同义词映射
from library_agent import local_parse_intent

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ========== 测试集 ==========
# 每条：问题文本、期望工具名、期望参数（子集匹配）、类别
TEST_CASES = [
    # --- 座位查询 ---
    ("三楼还有空位吗", "query_seats", {"floor": "三楼"}, "座位查询"),
    ("二楼A区还有位置吗", "query_seats", {"floor": "二楼", "area": "A区"}, "座位查询"),
    ("A区有多少座位", "query_seats", {"area": "A区"}, "座位查询"),
    ("一楼的情况怎么样", "query_seats", {"floor": "一楼"}, "座位查询"),
    ("三层C区空位", "query_seats", {"floor": "三楼", "area": "C区"}, "座位查询"),
    # --- 图书查询 ---
    ("有《百年孤独》吗", "query_books", {"title": "百年孤独"}, "图书查询"),
    ("有哪些历史书", "query_books", {"tag": "历史"}, "图书查询"),
    ("有没有计算机方面的书", "query_books", {"tag": "计算机"}, "图书查询"),
    ("推荐几本心理学书籍", "query_books", {"tag": "心理学", "recommend": True}, "图书查询"),
    # --- 智能推荐（扩展功能）---
    ("哪个区域最空", "recommend_seat", {}, "智能推荐"),
    ("推荐一个宽松的自习区域", "recommend_seat", {}, "智能推荐"),
    ("三楼哪里还有位置", "recommend_seat", {"floor": "三楼"}, "智能推荐"),
    # --- 馆规查询（扩展功能）---
    ("图书馆几点开门", "get_library_rules", {"category": "opening"}, "馆规查询"),
    ("借阅规则是什么", "get_library_rules", {"category": "borrow"}, "馆规查询"),
    ("占座有什么规定", "get_library_rules", {"category": "seat"}, "馆规查询"),
    # --- 异常处理：能力边界 ---
    ("今天天气怎么样", None, {}, "异常处理"),
    ("帮我写一首诗", None, {}, "异常处理"),
    ("1+1等于几", None, {}, "异常处理"),
    # --- 多轮上下文继承 ---
    # （单独测试，见 test_context_inheritance）
]

# 多轮对话上下文测试：(第一轮, 第二轮, 期望第二轮工具, 期望参数)
CONTEXT_TESTS = [
    ("三楼A区还有位置吗", "那二楼呢？", "query_seats", {"floor": "二楼", "area": "A区"}),
    ("有哪些历史书", "那文学呢？", "query_books", {"tag": "文学"}),
]


def params_match(actual, expected):
    """检查期望参数是否都出现在实际参数中（子集匹配）。"""
    for k, v in expected.items():
        if k not in actual or actual[k] != v:
            return False
    return True


def run_evaluation():
    results = []
    for text, exp_tool, exp_args, category in TEST_CASES:
        tool, args = local_parse_intent(text)
        tool_ok = (tool == exp_tool)
        args_ok = params_match(args, exp_args)
        results.append({
            "question": text,
            "category": category,
            "expected_tool": exp_tool,
            "actual_tool": tool,
            "expected_args": exp_args,
            "actual_args": args,
            "tool_correct": tool_ok,
            "args_correct": args_ok,
            "success": tool_ok and args_ok,
        })

    # 上下文继承测试
    context_results = []
    for first, second, exp_tool, exp_args in CONTEXT_TESTS:
        tool1, args1 = local_parse_intent(first)
        ctx = {"tool": tool1, "args": args1}
        tool2, args2 = local_parse_intent(second, ctx)
        context_results.append({
            "turn1": first, "turn2": second,
            "expected_tool": exp_tool, "actual_tool": tool2,
            "expected_args": exp_args, "actual_args": args2,
            "success": (tool2 == exp_tool) and params_match(args2, exp_args),
        })

    total = len(results)
    tool_correct = sum(1 for r in results if r["tool_correct"])
    task_success = sum(1 for r in results if r["success"])
    ctx_total = len(context_results)
    ctx_success = sum(1 for r in context_results if r["success"])

    # 按类别统计
    by_category = {}
    for r in results:
        c = r["category"]
        by_category.setdefault(c, {"total": 0, "success": 0})
        by_category[c]["total"] += 1
        by_category[c]["success"] += 1 if r["success"] else 0

    summary = {
        "总测试用例": total,
        "工具调用正确数": tool_correct,
        "工具选择准确率": f"{tool_correct/total*100:.1f}%",
        "意图与必要参数匹配数": task_success,
        "意图与必要参数匹配率": f"{task_success/total*100:.1f}%",
        "多轮上下文用例": ctx_total,
        "多轮上下文成功数": ctx_success,
        "多轮上下文准确率": f"{ctx_success/ctx_total*100:.1f}%" if ctx_total else "N/A",
        "分类明细": by_category,
    }
    return results, context_results, summary


def print_report(results, context_results, summary):
    print("=" * 60)
    print("  图书馆座位查询助手 —— 自动评测报告")
    print("=" * 60)
    print("\n【一、逐条测试结果】")
    print(f"{'问题':<22}{'类别':<10}{'期望工具':<18}{'实际工具':<18}{'结果'}")
    print("-" * 78)
    for r in results:
        exp = r["expected_tool"] or "拒答(无工具)"
        act = r["actual_tool"] or "拒答(无工具)"
        mark = "✅" if r["success"] else "❌"
        print(f"{r['question']:<22}{r['category']:<10}{exp:<18}{act:<18}{mark}")

    print("\n【二、多轮上下文继承测试】")
    for r in context_results:
        mark = "✅" if r["success"] else "❌"
        print(f"  {mark} {r['turn1']} → {r['turn2']}")
        print(f"      期望: {r['expected_tool']} {r['expected_args']} | 实际: {r['actual_tool']} {r['actual_args']}")

    print("\n【三、汇总指标】")
    for k, v in summary.items():
        if k != "分类明细":
            print(f"  {k}: {v}")
    print("\n【四、分类明细】")
    for c, s in summary["分类明细"].items():
        print(f"  {c}: {s['success']}/{s['total']} ({s['success']/s['total']*100:.1f}%)")
    print("=" * 60)


if __name__ == "__main__":
    results, context_results, summary = run_evaluation()
    print_report(results, context_results, summary)
    if "--json" in sys.argv:
        out = os.path.join(SCRIPT_DIR, "evaluate_result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "detail": results, "context": context_results}, f, ensure_ascii=False, indent=2)
        print(f"\n评测结果已导出：{out}")
