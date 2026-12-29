"""
生成图书馆座位和图书的模拟数据（复现完善版）
改进：输出路径固定为脚本所在目录，不再依赖当前工作目录。
"""

import json
import os
import random

random.seed(42)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

floors = ["一楼", "二楼", "三楼"]
areas = ["A区", "B区", "C区", "D区"]
seats_per_area = 100

seats_data = []
for floor in floors:
    for area in areas:
        available = random.randint(0, seats_per_area)
        seats_data.append({
            "floor": floor,
            "area": area,
            "total_seats": seats_per_area,
            "available_seats": available,
        })

all_tags = [
    "历史", "科学", "数学", "文学", "哲学",
    "艺术", "计算机", "经济学", "心理学", "政治学",
    "社会学", "教育", "医学", "工程",
]

books = [
    {"title": "红楼梦", "author": "曹雪芹", "tags": ["文学", "历史"], "total_copies": 8, "borrowed": 5},
    {"title": "百年孤独", "author": "加西亚·马尔克斯", "tags": ["文学"], "total_copies": 5, "borrowed": 3},
    {"title": "挪威的森林", "author": "村上春树", "tags": ["文学"], "total_copies": 4, "borrowed": 2},
    {"title": "活着", "author": "余华", "tags": ["文学"], "total_copies": 6, "borrowed": 4},
    {"title": "围城", "author": "钱钟书", "tags": ["文学", "社会学"], "total_copies": 5, "borrowed": 1},
    {"title": "平凡的世界", "author": "路遥", "tags": ["文学"], "total_copies": 7, "borrowed": 5},
    {"title": "骆驼祥子", "author": "老舍", "tags": ["文学"], "total_copies": 4, "borrowed": 0},
    {"title": "家", "author": "巴金", "tags": ["文学"], "total_copies": 3, "borrowed": 1},
    {"title": "白夜行", "author": "东野圭吾", "tags": ["文学"], "total_copies": 5, "borrowed": 3},
    {"title": "解忧杂货店", "author": "东野圭吾", "tags": ["文学"], "total_copies": 4, "borrowed": 4},
    {"title": "追风筝的人", "author": "卡勒德·胡赛尼", "tags": ["文学"], "total_copies": 5, "borrowed": 2},
    {"title": "小王子", "author": "安托万·德·圣埃克苏佩里", "tags": ["文学", "哲学"], "total_copies": 6, "borrowed": 3},
    {"title": "飘", "author": "玛格丽特·米切尔", "tags": ["文学", "历史"], "total_copies": 4, "borrowed": 2},
    {"title": "傲慢与偏见", "author": "简·奥斯汀", "tags": ["文学"], "total_copies": 5, "borrowed": 1},
    {"title": "呼啸山庄", "author": "艾米莉·勃朗特", "tags": ["文学"], "total_copies": 3, "borrowed": 0},
    {"title": "1984", "author": "乔治·奥威尔", "tags": ["文学", "政治学"], "total_copies": 5, "borrowed": 4},
    {"title": "杀死一只知更鸟", "author": "哈珀·李", "tags": ["文学", "社会学"], "total_copies": 4, "borrowed": 2},
    {"title": "月亮与六便士", "author": "毛姆", "tags": ["文学", "哲学"], "total_copies": 3, "borrowed": 1},
    {"title": "霍乱时期的爱情", "author": "加西亚·马尔克斯", "tags": ["文学"], "total_copies": 4, "borrowed": 3},
    {"title": "绿山墙的安妮", "author": "L.M. Montgomery", "tags": ["文学"], "total_copies": 3, "borrowed": 1},
    {"title": "史记", "author": "司马迁", "tags": ["历史"], "total_copies": 5, "borrowed": 2},
    {"title": "资治通鉴", "author": "司马光", "tags": ["历史"], "total_copies": 3, "borrowed": 0},
    {"title": "人类简史", "author": "尤瓦尔·赫拉利", "tags": ["历史", "社会学"], "total_copies": 8, "borrowed": 6},
    {"title": "明朝那些事儿", "author": "当年明月", "tags": ["历史"], "total_copies": 10, "borrowed": 7},
    {"title": "万历十五年", "author": "黄仁宇", "tags": ["历史"], "total_copies": 4, "borrowed": 3},
    {"title": "全球通史", "author": "斯塔夫里阿诺斯", "tags": ["历史"], "total_copies": 3, "borrowed": 1},
    {"title": "中国近代史", "author": "徐中约", "tags": ["历史"], "total_copies": 4, "borrowed": 2},
    {"title": "春秋左传", "author": "左丘明", "tags": ["历史"], "total_copies": 2, "borrowed": 0},
    {"title": "罗马帝国衰亡史", "author": "爱德华·吉本", "tags": ["历史", "政治学"], "total_copies": 3, "borrowed": 1},
    {"title": "第三帝国的兴亡", "author": "威廉·夏伊勒", "tags": ["历史", "政治学"], "total_copies": 2, "borrowed": 1},
    {"title": "物种起源", "author": "达尔文", "tags": ["科学"], "total_copies": 4, "borrowed": 2},
    {"title": "时间简史", "author": "斯蒂芬·霍金", "tags": ["科学"], "total_copies": 6, "borrowed": 4},
    {"title": "上帝掷骰子吗", "author": "曹天元", "tags": ["科学", "数学"], "total_copies": 5, "borrowed": 3},
    {"title": "自私的基因", "author": "理查德·道金斯", "tags": ["科学"], "total_copies": 4, "borrowed": 2},
    {"title": "双螺旋", "author": "詹姆斯·沃森", "tags": ["科学", "医学"], "total_copies": 2, "borrowed": 0},
    {"title": "发现者", "author": "丹尼尔·布尔斯廷", "tags": ["科学", "历史"], "total_copies": 2, "borrowed": 1},
    {"title": "从一到无穷大", "author": "乔治·伽莫夫", "tags": ["科学", "数学"], "total_copies": 3, "borrowed": 2},
    {"title": "量子力学史话", "author": "曹天元", "tags": ["科学"], "total_copies": 3, "borrowed": 1},
    {"title": "基因传", "author": "悉达多·穆克吉", "tags": ["科学", "医学"], "total_copies": 2, "borrowed": 1},
    {"title": "宇宙简史", "author": "斯蒂芬·霍金", "tags": ["科学"], "total_copies": 4, "borrowed": 3},
    {"title": "数学之美", "author": "吴军", "tags": ["数学", "计算机"], "total_copies": 6, "borrowed": 4},
    {"title": "费马大定理", "author": "西蒙·辛格", "tags": ["数学", "科学"], "total_copies": 3, "borrowed": 1},
    {"title": "古今数学思想", "author": "M.克莱因", "tags": ["数学", "历史"], "total_copies": 2, "borrowed": 0},
    {"title": "什么是数学", "author": "R·柯朗", "tags": ["数学"], "total_copies": 3, "borrowed": 2},
    {"title": "概率论与数理统计", "author": "陈希孺", "tags": ["数学"], "total_copies": 5, "borrowed": 3},
    {"title": "线性代数及其应用", "author": "Gilbert Strang", "tags": ["数学", "计算机"], "total_copies": 4, "borrowed": 3},
    {"title": "具体数学", "author": "高德纳", "tags": ["数学", "计算机"], "total_copies": 2, "borrowed": 1},
    {"title": "统计学的世界", "author": "David S. Moore", "tags": ["数学", "经济学"], "total_copies": 3, "borrowed": 1},
    {"title": "道德经", "author": "老子", "tags": ["哲学"], "total_copies": 5, "borrowed": 2},
    {"title": "论语", "author": "孔子", "tags": ["哲学", "历史"], "total_copies": 6, "borrowed": 3},
    {"title": "庄子", "author": "庄子", "tags": ["哲学"], "total_copies": 4, "borrowed": 1},
    {"title": "理想国", "author": "柏拉图", "tags": ["哲学", "政治学"], "total_copies": 4, "borrowed": 2},
    {"title": "存在与时间", "author": "海德格尔", "tags": ["哲学"], "total_copies": 2, "borrowed": 1},
    {"title": "纯粹理性批判", "author": "康德", "tags": ["哲学"], "total_copies": 2, "borrowed": 0},
    {"title": "查拉图斯特拉如是说", "author": "尼采", "tags": ["哲学"], "total_copies": 3, "borrowed": 2},
    {"title": "中国哲学简史", "author": "冯友兰", "tags": ["哲学", "历史"], "total_copies": 4, "borrowed": 2},
    {"title": "西方哲学史", "author": "罗素", "tags": ["哲学", "历史"], "total_copies": 3, "borrowed": 1},
    {"title": "沉思录", "author": "马可·奥勒留", "tags": ["哲学"], "total_copies": 4, "borrowed": 2},
    {"title": "艺术的故事", "author": "贡布里希", "tags": ["艺术", "历史"], "total_copies": 3, "borrowed": 2},
    {"title": "美的历程", "author": "李泽厚", "tags": ["艺术", "哲学"], "total_copies": 4, "borrowed": 1},
    {"title": "西方美术史", "author": "丁宁", "tags": ["艺术"], "total_copies": 2, "borrowed": 0},
    {"title": "书法有法", "author": "孙晓云", "tags": ["艺术"], "total_copies": 2, "borrowed": 1},
    {"title": "光影之美", "author": "迈克尔·弗里曼", "tags": ["艺术"], "total_copies": 2, "borrowed": 0},
    {"title": "深入理解计算机系统", "author": "Randal E. Bryant", "tags": ["计算机"], "total_copies": 5, "borrowed": 4},
    {"title": "算法导论", "author": "Thomas H. Cormen", "tags": ["计算机", "数学"], "total_copies": 4, "borrowed": 3},
    {"title": "计算机程序设计艺术", "author": "高德纳", "tags": ["计算机", "数学"], "total_copies": 2, "borrowed": 1},
    {"title": "人工智能：一种现代方法", "author": "Stuart Russell", "tags": ["计算机"], "total_copies": 3, "borrowed": 2},
    {"title": "数据密集型应用系统设计", "author": "Martin Kleppmann", "tags": ["计算机"], "total_copies": 3, "borrowed": 2},
    {"title": "Python编程从入门到实践", "author": "Eric Matthes", "tags": ["计算机"], "total_copies": 6, "borrowed": 5},
    {"title": "设计模式", "author": "GoF", "tags": ["计算机"], "total_copies": 3, "borrowed": 1},
    {"title": "深度学习", "author": "Ian Goodfellow", "tags": ["计算机"], "total_copies": 3, "borrowed": 3},
    {"title": "统计学习方法", "author": "李航", "tags": ["计算机", "数学"], "total_copies": 4, "borrowed": 3},
    {"title": "自然语言处理综述", "author": "Daniel Jurafsky", "tags": ["计算机"], "total_copies": 2, "borrowed": 1},
    {"title": "国富论", "author": "亚当·斯密", "tags": ["经济学", "历史"], "total_copies": 3, "borrowed": 1},
    {"title": "经济学原理", "author": "曼昆", "tags": ["经济学"], "total_copies": 6, "borrowed": 4},
    {"title": "资本论", "author": "马克思", "tags": ["经济学", "政治学", "哲学"], "total_copies": 3, "borrowed": 1},
    {"title": "穷查理宝典", "author": "彼得·考夫曼", "tags": ["经济学", "哲学"], "total_copies": 4, "borrowed": 3},
    {"title": "黑天鹅", "author": "纳西姆·塔勒布", "tags": ["经济学", "数学"], "total_copies": 3, "borrowed": 2},
    {"title": "货币战争", "author": "宋鸿兵", "tags": ["经济学", "历史"], "total_copies": 5, "borrowed": 3},
    {"title": "心理学与生活", "author": "Richard Gerrig", "tags": ["心理学"], "total_copies": 5, "borrowed": 3},
    {"title": "思考，快与慢", "author": "丹尼尔·卡尼曼", "tags": ["心理学", "经济学"], "total_copies": 4, "borrowed": 3},
    {"title": "乌合之众", "author": "古斯塔夫·勒庞", "tags": ["心理学", "社会学"], "total_copies": 6, "borrowed": 4},
    {"title": "梦的解析", "author": "弗洛伊德", "tags": ["心理学"], "total_copies": 3, "borrowed": 1},
    {"title": "自卑与超越", "author": "阿德勒", "tags": ["心理学"], "total_copies": 4, "borrowed": 3},
    {"title": "乡土中国", "author": "费孝通", "tags": ["社会学"], "total_copies": 5, "borrowed": 3},
    {"title": "社会契约论", "author": "卢梭", "tags": ["社会学", "政治学", "哲学"], "total_copies": 4, "borrowed": 1},
    {"title": "娱乐至死", "author": "尼尔·波兹曼", "tags": ["社会学"], "total_copies": 4, "borrowed": 2},
    {"title": "枪炮、病菌与钢铁", "author": "贾雷德·戴蒙德", "tags": ["社会学", "历史", "科学"], "total_copies": 5, "borrowed": 4},
    {"title": "规训与惩罚", "author": "米歇尔·福柯", "tags": ["社会学", "哲学"], "total_copies": 2, "borrowed": 1},
    {"title": "教育的目的", "author": "怀特海", "tags": ["教育", "哲学"], "total_copies": 2, "borrowed": 1},
    {"title": "爱弥儿", "author": "卢梭", "tags": ["教育", "哲学"], "total_copies": 3, "borrowed": 1},
    {"title": "儿童心理学", "author": "皮亚杰", "tags": ["教育", "心理学"], "total_copies": 2, "borrowed": 0},
    {"title": "本草纲目", "author": "李时珍", "tags": ["医学", "历史"], "total_copies": 2, "borrowed": 0},
    {"title": "医学史", "author": "罗伊·波特", "tags": ["医学", "历史"], "total_copies": 2, "borrowed": 1},
    {"title": "人体的奥秘", "author": "比尔·布莱森", "tags": ["医学", "科学"], "total_copies": 3, "borrowed": 2},
    {"title": "工程学：无尽的前沿", "author": "欧阳莹之", "tags": ["工程", "科学"], "total_copies": 2, "borrowed": 0},
    {"title": "结构之美", "author": "J.E.戈登", "tags": ["工程"], "total_copies": 2, "borrowed": 0},
]

books_data = []
for b in books:
    books_data.append({
        "title": b["title"], "author": b["author"], "tags": b["tags"],
        "total_copies": b["total_copies"], "borrowed": b["borrowed"],
        "available_copies": b["total_copies"] - b["borrowed"],
    })

out_path = os.path.join(SCRIPT_DIR, "library_data.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump({"seats": seats_data, "books": books_data}, f, ensure_ascii=False, indent=2)

print(f"✅ 数据生成完成！")
print(f"   - 座位数据：{len(seats_data)} 条（{len(floors)}层 × {len(areas)}区）")
print(f"   - 图书数据：{len(books_data)} 本")
print(f"   保存至：{out_path}")
