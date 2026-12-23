# 词书数据来源

## 词目、词频和音标

《考研英语（一）大纲词汇 · 2024 版》按 NETEMVocabulary 提供的 2024 大纲转录锁定 5,530 个词条，保留其行号作为稳定 ID，原样保留词头大小写。列表的「考频优先」使用源表的「真题次数」字段，即 2005–2023 年考研真题词表中的出现次数。源表另有跨考试语料词频，两者口径不同。音标随源表提供，源表记录了有道读音的出处。[锁定版本](https://github.com/exam-data/NETEMVocabulary/tree/1ba76d1410375fc1d86b9cec29145ab865212c5c) · [字段来源](https://github.com/exam-data/NETEMVocabulary/blob/master/docs/sources.md)

词性释义优先采用 ECDICT 的词性行，再使用大纲转录的简释和项目整理的特殊词条。WordNet 3.0 用于取得可解释的派生关系与词组，并为部分自动构词拆解提供词族证据。常见易混词、重点熟词僻义和部分构词由项目单独编写。[ECDICT](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a) · [Princeton WordNet](https://wordnet.princeton.edu/)

## 例句与真题参考

双击查词的离线索引使用制书时锁定的 ECDICT，提取释义、音标与词形字段。考纲词优先使用已有词卡。 [ECDICT 固定版本](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a)

- 真题出处索引沿用锁定版 NETEMVocabulary 的「例句来源」，按年份、卷别和篇章生成链接。2011 年及之后的在线篇章指向得意英语，较早年份和写作等篇目指向结构化真题档案。索引仅收录定位信息。[NETEMVocabulary 例句来源](https://github.com/exam-data/NETEMVocabulary/blob/1ba76d1410375fc1d86b9cec29145ab865212c5c/docs/sources.md) · [得意英语](https://english.deyideyi.com/) · [真题档案](https://github.com/LIziak112/structured-kaoyan-english)
- 词卡上的真题摘录为手工核对的短引文，中文为项目译文。点击年份和篇章可跳转到得意英语原文，支持文本定位的浏览器会尝试标出摘录。补充练习例句折叠在真题区下方，供离线查阅。[2026 英语一 Text 4](https://english.deyideyi.com/papers/2026-eng1/text4/) · [得意英语用户协议](https://english.deyideyi.com/terms/)
- 本机附加的双语真题例句使用锁定版 NETEMVocabulary 的原文、译文和出处字段。只纳入可定位的考研条目，按词形字段检验词头及其屈折变化。本机周测已有对应题组时再核对正文、题干或原选项。词卡保留人工校对的摘录，附加索引单独保存在本机。
- 带填空的真题题干用该题正确选项及其核对过的译文补全，并在出处中标明选项。无法核对答案译文时，优先使用包含该词的其他完整真题例句。没有可用摘录的词保留真题出处，在例句页展示双语练习例句。

- Tatoeba 双语例句标有英文、中文句子编号和署名。少量缺失的作者名使用「Tatoeba contributor」。句子保留原文与译文，除去首尾空白。Tatoeba 默认文本许可为 CC BY 2.0 FR。[Tatoeba 使用说明](https://tatoeba.org/en/terms_of_use) · [CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/)
- Global Voices 社群的中英平行句来自 OPUS GlobalVoices v2018q4，标有对应的双语数据段编号。只保留通过双语义项关键词与长度筛选的例句。源站使用 CC BY 3.0，OPUS 对齐数据里的单段出处可按词卡标注的编号定位。[Global Voices 再发布说明](https://globalvoices.org/about/global-voices-attribution-policy/) · [OPUS 数据](https://opus.nlpl.eu/datasets/GlobalVoices) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)
- 项目自编例句用于重点词、常见功能词和语料缺口。填空题使用全句中的原有拼写或屈折形式，并为定位语境提供参考译文。自动选句所推断的义项来自译文关键词匹配，未匹配时留空。
- 得意英语用于人工核对少量词的考点与义项，例如 adapt、adopt 和 address。核对说明及来源链接隶属于各自词卡，与全书的 NETEM 排序字段分别保留。[得意英语考频说明](https://english.deyideyi.com/words/) · [用户协议](https://english.deyideyi.com/terms/)

词包保留相应资源的许可及归属，NETEM 部分按 CC BY-NC-SA 4.0 使用。语料自动匹配和主题抽查的结果适用于课程原型。易混辨析、构词拆解及熟词僻义按有依据的词条提供。完整内容的后续复核可直接修改制书脚本旁的编辑表。

## 重建

默认从临时目录中的 `gpt-vocab-corpus` 读取语料缓存。更新时可执行 `python -B tools/build_book.py --download --audit`，或通过 `--sources` 指向已有源文件的目录。词卡不依赖这些原始压缩包即可离线运行。

可通过 `python -B tools/build_exam_references.py` 从同一份 `netem.json` 和 `tools/exam_examples.tsv` 生成 `data/exam_references.json`。加 `--local-examples` 从本地词汇源和题库重建 `data/exam_examples.local.json`。

易混词候选库可由 `python -B tools/build_confusables.py` 重建。它沿用 ECDICT 释义，按相邻字母转置和编辑距离筛选近形词，兼用少量手工核对的词组。考纲外候选只用于答题干扰项和错因解释。

## 每周真题

- 周测以用户放在项目内的 44 份 PDF 为原卷，保留原题的年份、卷别、题号和 PDF 页码。2000–2025 年从固定版本的结构化档案取得题组与参考答案，和本地 PDF 做文本匹配，未匹配的题组不收录。2026 年直接解析 PDF，使用已查阅的参考答案与项目整理的参考译文。2026 英语一 Text 4 的答案已核对得意英语。 [结构化真题及许可](https://github.com/LIziak112/structured-kaoyan-english/tree/ce0e9ac7c48e74738ffaeb04ff7033e69ea314c9) · [2026 英语一 Text 4](https://english.deyideyi.com/papers/2026-eng1/text4/) · [2026 英语一答案](https://static.kaoyan.cn/file/question/2025/12/27/4644ae5c80a12b9a2135e54dc56c0724.pdf#page=25) · [2026 英语二答案](https://static.kaoyan.cn/file/question/2025/12/27/73ddc93ef0849e1c5809476a040e9eec.pdf#page=23)
- 客观题使用题库中的参考答案离线批改。得意英语覆盖的题组在交卷后附上篇章解析链接，早期卷提供真题档案链接。写作和缺少可核对材料的题组不进入题库。生成的题库和 PDF 随本机数据保留。 [得意英语题库说明](https://english.deyideyi.com/) · [得意英语用户协议](https://english.deyideyi.com/terms/)

