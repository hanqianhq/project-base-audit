# project-base-audit

> 给本地一堆项目做「基座体检」：**agent 在这个项目里要跑几次冤枉路。**

你手上有 A、B、C 十几个项目，想让 AI 帮你干活。有的它一次就改对，有的它绕三圈还在猜——差别不在模型，在项目的**基座**：能不能一条命令起来、改完三十秒能不能知道对不对、有没有那份「不说就会做错」的事实清单。

这个工具扫一遍，把所有项目按「补一下能涨多少」排出来。

```bash
python3 scripts/audit.py --root ~/code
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
python3 scripts/audit.py --root ~/code

# 只看最烂的 5 个，落一份 JSON
python3 scripts/audit.py --root ~/code --top 5 --json /tmp/r.json

# 导出 CSV 丢进表格里排序
python3 scripts/audit.py --root ~/code --format csv --out report.csv

# 换一套权重（团队里 agent 主要用来跑验证，不是写新功能）
python3 scripts/audit.py --root ~/code --config my-weights.json

# 仓库根目录里还有多个独立 package 时，显式展开嵌套项目
python3 scripts/audit.py --root ~/code/monorepo --include-nested
```

零依赖，Python 3.8+。一次遍历收集全部元信息，扫几十个项目通常在 1 秒内。

### 作为 agent skill 安装

想让它被 agent 自动调用（而不是每次手敲命令），放到 skills 目录：

```bash
git clone https://github.com/hanqianhq/project-base-audit.git ~/.agents/skills/project-base-audit
ln -s ~/.agents/skills/project-base-audit ~/.claude/skills/project-base-audit   # Claude Code
```

之后直接说「给我这些项目做个基座体检」就会触发。`SKILL.md` 是给 agent 看的操作手册，`README.md`（本文件）是给人看的。

### 对单个项目出处方

```bash
python3 scripts/audit.py --root ~/code/my-app --plan
```

输出要补的动作清单（每条带文件和验收方式），再附上 git 历史里的修复提交和改动最频繁的文件，当作写 AGENTS.md 的原料。只出草案，不改文件。

需要把审计结果交给另一个 agent 继续建设时，用 `--bootstrap`：

```bash
python3 scripts/audit.py --root ~/code/my-app --bootstrap --format json --out agent-foundation.json
```

它会输出基建合同草案，包含已发现的能力、缺少的能力、候选文件和责任归属。写入策略固定为 `plan_only`。

### 项目边界与能力摘要

`--root` 本身已经是一个项目时，默认只扫描这个根目录。这样一个仓库里的 `backend`、`frontend`、`tests`、`scripts` 不会被重复列成项目。需要审计 monorepo 内部 package 时，显式加 `--include-nested`。

JSON 输出除了分数和风险，还包含 `capabilities`。它记录扫描到的启动、验证、数据只读入口、agent hooks、项目 skills、文档索引、migration 和 CI 证据，供后续基建处方或其他 agent 直接消费。能力摘要描述扫描到的入口，不代表命令已经在当前环境成功执行。

Agent 兼容性按能力发现，不把某个工具当成唯一标准。扫描器识别 `.agents/skills`、`.dsh/skills`、`.claude/skills`、`.codex/skills`、`.cursor/skills`，以及 `.agents/rules`、`.cursor/rules` 等规则目录。项目可以维护一份正本，再用软链接或工具适配目录暴露给不同 agent。

`capabilities.release` 会记录 CI workflow、readiness、发布后 smoke、回滚和发布摘要证据。它只检查配置和脚本文本，不执行发布，也不把“有 health 检查”自动当成业务验证通过。

结果还会区分 `skill_findings`、`project_findings`、`interaction_findings` 和 `verification_needed`。扫描器覆盖不足先归到 skill，项目确实缺少的入口归到项目，通用规则和项目特殊结构之间的适配问题归到交互，证据不足的内容保留为待复核。

---

## 两种看法

### HTML 报告（推荐，首次体检用）

```bash
python3 scripts/audit.py --root ~/code --format html --open
```

生成一个自包含单文件，零外部依赖，双击就能看：

- 顶部一句话结论 + 三个统计（项目数 / 70 分以上 / 被门槛卡住）
- 总览表：分数、档位、卡点、最短板
- 动手顺序：按「补一下能涨多少」排
- 每个项目一张卡：七维条形图 + 证据 + 压制原因

配色是黑白灰，优先级靠灰度层级和条长表达，不用颜色喊。

### Markdown（终端里直接看）

```bash
python3 scripts/audit.py --root ~/code
```

```
| 项目      | 类型      | 主语言 | 分数/100 | 档位  | 卡点        | 最短板          |
|-----------|-----------|--------|----------|-------|-------------|-----------------|
| projA     | web-app   | js     | 80.8     | 可用  | —           | ops 25、run 65  |
| projB     | py-service| py     | 19.5     | 不可用| ⚠ 起不来    | context 0、ops 0|
| projC     | py-script | py     | 0.0      | 不可用| ⚠ 起不来/验不了 | run 0、verify 0 |

## 动手顺序（按「补一下能涨多少」排，不按分数排）

1. projB（19.5 分）— 先补 context（当前 0/100），预估 +21 分
2. projA（80.8 分）— 先补 ops（当前 25/100），预估 +9 分
```

排序不等于按分数。**一个 20 分的项目补一条命令能跳到 50，比一个 85 分的补到 90 值钱得多。**

---

## 打分是百分制

七个维度各自满分 100，按权重加权得出总分 0–100：

```
总分 = Σ(维度分 × 权重) / Σ权重
```

| 分数 | 档位 | 含义 |
|---|---|---|
| 85+ | 成熟 | agent 能独立干活，人只需要 review |
| 70–84 | 可用 | 能干活，但每次都要人补一句话 |
| 50–69 | 欠账 | 能改，但验证不了，靠猜 |
| 30–49 | 裸奔 | 改一处崩一处，agent 会开始编 |
| <30 | 不可用 | 不建议让 agent 碰 |

**门槛不是扣分，是封顶**：`run` 或 `verify` 低于 40 时，总分强制压到 60 以下。报告里同时显示原始加权分和压制后的分，压制原因写在卡片上。

不想要这个压制、只看纯加权平均，把它关掉：

```json
{"gate": {"cap": 100}}
```

---

## 七个维度

| 维度 | 权重 | 测什么 |
|---|---|---|
| `run` | 25% | 一条命令能不能起来 |
| `verify` | 20% | 改完三十秒内能不能知道对错 |
| `context` | 15% | AGENTS.md 是帮 agent 少走弯路，还是每轮在收税 |
| `docs` | 15% | 有没有「查什么去哪」的索引 |
| `ops` | 10% | 有没有统一入口，把 N 步压成 1 步 |
| `guard` | 10% | 出错能不能回来，会不会误伤生产（含数据通道） |
| `fresh` | 5% | 文档比代码旧多少——过期的文档比没有更糟 |

### context 不数行数，数「上下文税」

有 AGENTS.md 不等于有资产。三百行、全是「你应该保持代码风格一致」的文档是**负资产**——每轮都占窗口，把有用的内容挤出去。

所以这一维同时看四个指标：**信号密度**（真知识占比）、**路径有效性**（引用的文件还在不在）、**长度预算**、**上下文税**（说教句 / 代码块 / 清单条数）。

关键区分：`必须 / 不要 / 否则` 是护栏，`应该 / 建议 / 尽量` 是说教。前者提供信息，后者只占篇幅。

### 风险单独叫停，不进分数

有六种情况不看分数，直接标红：

| 风险 | 为什么必须单独标 |
|---|---|
| 真实 `.env` 没进 `.gitignore` | 凭据可能已进 git 历史，补 .gitignore 只能止血 |
| 有数据库，但没有查询入口 | agent 只能自己拼连接串直连生产，一次 UPDATE 就是事故 |
| 查询入口没写只读约束 | 模型会认为写操作也被允许 |
| AGENTS.md 引用路径半数失效 | 文档已和代码脱节，会主动误导 |
| AGENTS.md 超过 300 行 | 每轮占上下文，理解力反而下降 |
| 有 migration 但没有 CI | 改库没人拦 |

一个 90 分的项目照样可能把生产密钥提交上去了。所以分数排序，红旗叫停，两件事分开。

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
