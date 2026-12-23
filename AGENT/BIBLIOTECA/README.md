BIBLIOTECA — 智能图书馆助手



1\. 项目介绍



本项目以虚拟图书馆为应用场景，参考了钱伟长图书馆的部分布局场景，

结合自然语言处理、大语言模型和 Agent 技术，

实现智能座位查询、座位推荐及图书馆信息咨询功能。



2\. 主要功能



\- 图书馆楼层布局及座位状态可视化

\- 基于自然语言的智能座位查询与推荐

\- 支持多轮连续对话

\- 座位状态与客流动态模拟

\- 图书馆运营信息查询

\- 接口故障模拟

\- 系统功能测试与性能评估



3\. 运行环境



\- Python 3.12

\- Streamlit

\- SQLite

\- DeepSeek API



4\. 依赖安装



在项目根目录打开终端，执行：



&#x20;   python -m pip install -r requirements.txt



&#x20;5. 项目启动



在项目根目录执行：



&#x20;   python -m streamlit run app.py



程序启动后，通过浏览器访问系统网页。



6\. API 配置



本项目使用 DeepSeek API 实现智能对话功能。



出于安全考虑，项目不提供真实 API Key。

用户可在网页侧边栏手动输入自己的 DeepSeek API Key。



未配置 API Key 时，仍可启动网页，

但使用在线 AI 对话功能前需要完成 API 配置。



&#x20;7. 测试说明



项目提供 test\_library.py 测试文件，

以及 evaluation.py 评估模块。



8\. 项目信息



课程：自然语言处理（NLP）

小组：Group 11

项目名称：图书馆座位查询助手AGENT

