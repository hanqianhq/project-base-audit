# project-base-audit

给 agent 看的。给人看的是 `README.md`，skill 触发后的操作手册是 `SKILL.md`。

## 命令

- `make test`：自测，改完必须跑，2 秒内结束
- `make dev ROOT=~/code`：扫一个目录
- `python3 scripts/audit.py --root <项目> --plan`：单个项目出处方

macOS 没有 `python`，命令一律用 `python3`。

## 改代码前要知道的

- 必须零依赖：只用 Python 3.8 标准库。不要引入 pip 包，否则装成 skill 后直接跑不起来。
- 打分逻辑全在 `scripts/audit.py`，每个维度一个 `check_*` 函数；HTML 渲染在 `scripts/html_report.py`。
- 改了任一维度的判据，必须同步改三处：`scripts/audit.py`、`references/rubric.md` 的说明、`tests/selftest.py` 的样本。只改代码，文档就会说谎。
- 加新样本项目时，`tests/selftest.py` 里「应发现 N 个项目」的 N 要跟着改。
- 原则是宁可低估：判据拿不准时给低分。虚高会让用户以为不用管了。
- 每发现一类误报，先在 `tests/selftest.py` 加一个复现样本，再改判据。路由被当成路径就是这样修的（`routes-app` 样本）。

## 不要做

- 不要让 `--plan` 或任何命令写入被扫描的项目。工具只出草案。
- 不要在 `SKILL.md` 里写死安装路径，它可能装在任何工具的 skills 目录下。
