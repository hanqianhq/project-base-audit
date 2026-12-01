# project-base-audit

> 给本地一堆项目做「基座体检」：**agent 在这个项目里要跑几次冤枉路。**

你手上有 A、B、C 十几个项目，想让 AI 帮你干活。有的它一次就改对，有的它绕三圈还在猜——差别不在模型，在项目的**基座**：能不能一条命令起来、改完三十秒能不能知道对不对、有没有那份「不说就会做错」的事实清单。

这个工具扫一遍，把所有项目按「补一下能涨多少」排出来。

```bash
python scripts/audit.py --root ~/code
```

---

## 为什么不是 checklist

「有没有 AGENTS.md」是最容易测、也最没用的指标。有，但里面写着「本项目使用 React + TypeScript」——跟没有一样，agent 三十秒能自己读出来，你只是给它每轮加了两百 token 的税。

所以每个维度都过两道闸：**存在性 + 有效性**。判据始终是同一个问题：

> 从「我想知道 X」到「我拿到 X」，要几步？

`AGENTS.md` 的分数不看它存不存在，看它的**信号密度**——命中「必须 / 否则 / 会挂 / 别删 / legacy」这类词的行数占比。模板化的项目介绍人人都会写，**「改 schema 必须同时改 A 和 B，否则线上会挂」只有踩过的人才写得出来**。

---

## 快速开始

```bash
git clone <this-repo> && cd project-base-audit

# 扫描（默认输出 markdown）
python scripts/audit.py --root ~/code

# 只看最烂的 5 个，落一份 JSON
python scripts/audit.py --root ~/code --top 5 --json /tmp/r.json

# 导出 CSV 丢进表格里排序
python scripts/audit.py --root ~/code --format csv --out report.csv

# 换一套权重（团队里 agent 主要用来跑验证，不是写新功能）
python scripts/audit.py --root ~/code --config my-weights.json
```

零依赖，Python 3.8+。一次遍历收集全部元信息，扫几十个项目通常在 1 秒内。

---

## 输出长这样

```
| 项目      | 类型      | 主语言 | 分数  | 档位  | 卡点        | 最短板          |
|-----------|-----------|--------|-------|-------|-------------|-----------------|
| projA     | web-app   | js     | 80.8  | 可用  | —           | ops 25、run 65  |
| projB     | py-service| py     | 19.5  | 不可用| ⚠ 起不来    | context 0、ops 0|
| projC     | py-script | py     | 0.0   | 不可用| ⚠ 起不来/验不了 | run 0、verify 0 |

## 动手顺序（按「补一下能涨多少」排，不按分数排）

1. projB（19.5 分）— 先补 context（当前 0/100），预估 +21 分
2. projA（80.8 分）— 先补 ops（当前 25/100），预估 +9 分
```

排序不等于按分数。**一个 20 分的项目补一条命令能跳到 50，比一个 85 分的补到 90 值钱得多。**

---

## 七个维度

| 维度 | 权重 | 测什么 |
|---|---|---|
| `run` | 25% | 一条命令能不能起来 |
| `verify` | 20% | 改完三十秒内能不能知道对错 |
| `context` | 15% | 常驻上下文里有多少条是真知识（不是套话） |
| `docs` | 15% | 有没有「查什么去哪」的索引 |
| `ops` | 10% | 有没有统一入口，把 N 步压成 1 步 |
| `guard` | 10% | 出错能不能回来（`.env`、migration、CI） |
| `fresh` | 5% | 文档比代码旧多少——过期的文档比没有更糟 |

**门槛规则**：`run` 或 `verify` 低于 40，总分强制压到 60 以下。起不来、验不了，其余维度分数再高都是纸面。加权平均会掩盖这个事实，木桶效应必须显式表达。

细则（含每一维的满分条件、已知误判）见 [`references/rubric.md`](references/rubric.md)。

---

## 它认得哪些项目

不只认 Web。

Node / Python / Go / Rust / Java / Kotlin / Scala / Ruby / PHP / C# / C-C++ / Swift / Dart / Elixir / Haskell / Julia / R / Lua，以及 Unity / Unreal / Godot、Flutter / Android、静态页、笔记库、notebook 分析目录。

**不同类型用不同的尺子**：笔记库不参与「启动命令」评分，静态页不需要「跑测试」，游戏项目的「运行」是打开编辑器所以不参与 CLI 运行评分。剔除维度后剩余权重重归一。

认不出的标 `unknown` 排到末尾，不污染排名。

---

## 怎么用它指导 agent 补

查 [`references/playbook.md`](references/playbook.md)，每个维度都有处方：**做什么 · 验收标准 · 成本 · 什么时候别做**。

比如 `context` 那一节给的不是模板，是**挖掘方法**：

| 去哪找 | 找什么 |
|---|---|
| 最近 10 次 hotfix | 为什么会挂 |
| 被注释掉的代码 | 为什么不敢删 |
| 看起来没用但确实被调用的模块 | 谁在调 |
| 一个改动要同时动两处的地方 | 隐式耦合 |
| 本地能跑线上不行的差异 | 环境陷阱 |

---

## 局限（先看再信）

- 测的是**声明**，不是**实际**。`compose` 文件存在但挂了别人的镜像，照样给高分。`run` 分高只代表有入口，第一次必须人肉验一次。
- **刚 `git clone` 的仓库 mtime 全被重置**，`fresh` 会完全失真（全显示"同步"）。这个维度只对长期在本地演进的目录可信。
- 游戏项目、C/C++ 项目的 `run`/`verify` 天然偏低，这是事实不是误判——但也意味着这两类项目看分数时要打折。
- 分数不适用于跨类型比较。一个 70 分的笔记库和一个 70 分的后端服务，含义完全不同。

---

## License

MIT
