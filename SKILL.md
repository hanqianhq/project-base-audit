---
name: project-base-audit
description: 通用项目 Agent 基建体检与补强。扫描一个或多个项目，识别项目边界、启动与验证入口、数据访问、文档、规则、hooks、项目 skills 和 CI，按 agent 少走弯路的 ROI 排序，并生成不直接改项目的补强计划。当用户说「给项目打分」「做项目体检」「这些项目哪个最烂」「我的项目 agent 改不动」「AGENTS.md 该写什么」「怎么给项目补 skill / CLI / docs / rule」「项目离让 AI 独立干活还差什么」「帮我完善 agent 基建」时使用。支持普通仓库、monorepo、Web、服务、CLI、脚本、数据、游戏、文档和 skill 仓库。
agent_created: true
---

# 项目基座体检

> 一句话：**这个项目离「agent 能独立干活」还差什么，按补一下能涨多少排序。**

## 核心立场（先读这段，否则会做成 checklist 工具）

大部分这类工具死在同一个地方：数文件个数。有 `AGENTS.md` 就加分——可里面写着「本项目使用 React」，跟没有一样。

所以这里的每个分数都过两道闸：**存在性 + 有效性**。判据始终是同一个问题：

> **agent 在这个项目里，从「我想知道 X」到「我拿到 X」要几步？**

少一步就加分。加的这一步不能是"读一段散文然后自己拼"，那不算少。

---

## 工作流

### 第一步 · 扫

```bash
python3 <本 skill 目录>/scripts/audit.py --root <目录> --format html --open
```

`<本 skill 目录>` 就是这份 SKILL.md 所在的目录。装在哪个工具的 skills 目录下都一样，不要写死路径。

默认生成 `baseline-report-<时间>.html`——自包含单文件，零外部依赖，双击就能看。终端同时会打印前 8 个项目的分数，不用非得开浏览器。

**格式怎么选**：

| 场景 | 用法 |
|---|---|
| 首次体检、要给用户看 | `--format html --open` |
| 对话里直接读 | 默认 md，打到 stdout |
| 存进表格排序 | `--format csv --out r.csv` |
| 交给别的脚本处理 | `--format json` |

常用参数：

| 参数 | 用途 |
|---|---|
| `--root` | 扫描根目录（必给）。用户只说「我的项目」时，先问清在哪 |
| `--depth 3` | 递归深度。monorepo 密集或项目埋得深时加大 |
| `--include-nested` | root 本身是项目时，继续扫描内部 package。默认关闭，避免把 backend/frontend/tests/scripts 重复列出 |
| `--top 5` | 只看最差的 N 个 |
| `--only a,b` / `--exclude c,d` | 只看 / 排除指定项目 |
| `--format md\|json\|csv\|html` | 输出格式，默认 md |
| `--open` | html 生成后用浏览器打开 |
| `--config cfg.json` | 覆盖权重 / 阈值 / 忽略目录，只写要改的键 |
| `--json r.json` | 额外落一份 JSON，便于后续处理 |
| `--plan` | `--root` 指向单个项目时，输出补强处方，见第三步 |
| `--bootstrap` | 输出通用 Agent 基建合同和补强草案，默认只出计划，不写项目 |

把 `--root` 定在**项目的上一层**，别直接指到某个项目——它自己会识别边界。识别依据是 `.git`、包管理文件、构建文件、有入口的脚本目录；`node_modules`、`.venv`、`dist` 这类噪声自动跳过。

### 它认得哪些项目

不只认 Web。Node / Python / Go / Rust / Java / Kotlin / Scala / Ruby / PHP / C# / C-C++ / Swift / Dart / Elixir / Haskell / Julia / R / Lua，以及 Unity / Unreal / Godot、Flutter / Android、静态页、笔记库、notebook 分析目录。

**认不出的会标成 `unknown` 排到末尾**，不会污染排名。如果真实项目被漏掉，先 `--depth` 加大；还不行就是识别规则缺了，直接改 `PROJECT_MARKERS`。

`--root` 本身已经是项目时，默认把它作为一个整体。monorepo 内部 package 需要显式使用 `--include-nested`，否则仓库级规则、`.env.example` 和只读查询入口会被错误拆散。

不同类型用不同的尺子——笔记库不参与「启动命令」评分，游戏项目不参与「CLI 运行」评分，剔除维度后剩余权重重归一。细则见 `references/rubric.md`。

### 第二步 · 读

**先看风险，再看分数。**

每次报告先分清责任归属。扫描器覆盖不足归到 `skill_findings`，项目缺少能力归到 `project_findings`，通用规则和项目结构之间的适配问题归到 `interaction_findings`，证据不足的内容归到 `verification_needed`。不要把 skill 的盲区直接当成项目缺陷。

风险区列的是「现在会不会出事」，和项目做得好不好无关——一个 90 分的项目照样可能把生产密钥提交上去了。看到「有数据库，但没有查询入口」「真实 .env 没进 .gitignore」这类，先处理，别管分数。

然后看两列：**卡点** 和 **最短板**。

- **卡点** = `run` 或 `verify` 低于 40，总分被压到 60 以下。这两个是能力前提，不解决它，其他维度分数全是纸面。
- **最短板** = 权重 × 差距最大的那个维度，也就是「补它最划算」。

然后看「动手顺序」——它按 **补一下能涨多少** 排，不按分数排。一个 20 分的项目补一条命令能到 50，比一个 85 分的补到 90 值钱得多。

### 第三步 · 出处方

选定要补的项目后，对它单独跑：

```bash
python3 <本 skill 目录>/scripts/audit.py --root <项目目录> --plan
```

输出三块，全是草案，不改文件：

- **动作清单**：每条带要建/改的文件和验收方式
- **git 修复提交**：AGENTS.md 的原料。逐条问「不写进去，下一个 agent 还会踩吗」
- **改动最频繁的文件**：通常藏着隐式耦合，值得在 AGENTS.md 里点名
- **能力摘要**：当前已有的启动、验证、数据、agent 和文档入口，供后续执行计划复用

### 第四步 · 补

按处方逐条做，每条对应的写法查 `references/playbook.md`。agent 基建（hooks、权限、项目 skill、两份指令文件合并）见其中「agent 护栏」一节。

补完重跑一次扫描，对比分数。**没有涨，说明补错了地方。**

---

## 分档之后默认做什么

| 分档 | 分数 | 默认动作 |
|---|---|---|
| 成熟 | 85+ | **别再刷分**。边际收益断崖下降，去建特性地图和失败样本集 |
| 可用 | 70–84 | 补 `ops`，把散落的命令收成一个入口 |
| 欠账 | 50–69 | 先解 gate：`verify` 能否 30 秒内跑完单文件 |
| 裸奔 | 30–49 | 先跑 `make dev` 能不能成功，别的都是空谈 |
| 不可用 | <30 | 只做一件事：写 80 行 AGENTS.md，把必犯的错堵住 |

---

## 三条红线

**1. 不要直接改项目文件。** 先给结论和处方，等用户点头。这些是别人的仓库，改错一次损失的是信任。

**2. 不要给通用建议。** 「建议完善文档」「建议增加测试」——这类话一个字都不该出现。要么是「在 `package.json` 的 scripts 里加一行 `t:one: vitest run`」，要么不说。

**3. 不要为了让分数好看而堆文件。** 建一个空的 `docs/` 目录能骗过脚本，骗不过 agent。分数虚高比虚低危险——它会让人以为不用管了。

---

## 输出规范

给用户看的结论控制在四块，不要再加：

```
1. 总览表（项目 / 分数 / 卡点 / 最短板）
2. 先动哪个，为什么是它（一句 ROI 理由）
3. 那个项目的三条具体动作（带文件路径和代码）
4. 补完的验收标准（跑什么命令，分数该到多少）
```

**不要**把 JSON 原样贴出来，不要逐维度念一遍分数——那些是证据，不是结论。

JSON 结果里的 `capabilities` 是给 agent 和后续工具用的机器摘要。先读取它决定下一步是否已有启动、验证、只读数据入口、hooks、skills、文档索引和 CI，再结合分数选择补强动作。`capabilities` 只代表扫描证据，不等于已经运行成功。

兼容多个开发工具时，把 `.agents/skills` 和 `.agents/rules` 作为项目正本。扫描器会同时识别 DSH 的 `.dsh/skills`、Claude 的 `.claude/skills`、Codex 的 `.codex/skills`、Cursor 的 `.cursor/skills` 和对应规则目录。优先复用同一份 skill 内容，再为工具提供适配入口，不要维护多份容易漂移的正文。

发布型项目还应读取 `capabilities.release`。发现 workflow 不等于发现发布成功，项目需要明确 readiness、真实入口 smoke、业务 smoke、回滚和发布摘要的证据。Agent 报告发布状态时，必须把“验证中”和“已验证”分开。

需要把项目交给另一个 agent 建设时使用 `--bootstrap --format json`。先读取 `audit_quality` 和四类归属发现，再读取 `bootstrap_contract` 的缺少能力与候选文件。合同的 `write_policy` 为 `plan_only`，任何项目写入都需要单独授权。

---

## 参考文档

| 文件 | 什么时候读 |
|---|---|
| `references/rubric.md` | 用户问「这个分数怎么算的」「为什么我项目这么低」；或要改权重 |
| `references/playbook.md` | 确定要动手补的时候，按最短板查处方 |
