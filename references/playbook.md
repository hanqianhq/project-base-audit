# 处方库

> 按报告里的「最短板」查表。每条都给：**做什么 · 验收标准 · 成本 · 什么时候别做**。
>
> 原则：只补能减少往返的那一层。补完还是靠猜的，不要补。

---

## run 低 → 加一条启动命令

**症状**：agent 想跑起来看看，只能读 README 散文自己拼命令行，拼错三次放弃。

**处方**（按项目类型选一个，不要都上）：

```makefile
# Makefile —— 最小可用版，只要一条
dev:
	@test -f .env || cp .env.example .env
	npm run dev
```

```json
// package.json —— 前端项目改这一行就够
"scripts": { "dev": "next dev -p 3000" }
```

```python
# pyproject.toml —— python 项目
[tool.poetry.scripts]
dev = "uvicorn app.main:app --reload --port 8000"
```

关键不是"有命令"，是**命令自己处理缺环境**（`test -f .env || cp`）。否则 agent 第一次还是会被 `.env` 卡住，然后再来问你。

**验收**：`run` 从 0 涨到 55–70。真实标准只有一个——把项目 clone 到干净目录，`make dev` 一次成功。

**成本**：30 分钟。
**什么时候别做**：一次性脚本、跑完就删的验证代码。给它写启动脚本是纯浪费。

### 各语言的一条命令

| 类型 | 写进哪里 | 内容 |
|---|---|---|
| Node | `package.json` scripts | `"dev": "next dev"` / `"dev": "vite"` |
| Python | `Makefile` | `dev: uvicorn app.main:app --reload` |
| Go | `Makefile` | `dev: go run ./cmd/server` |
| Rust | `Makefile` | `dev: cargo run` |
| Flutter | `Makefile` | `dev: flutter run -d chrome` |
| .NET | `Makefile` | `dev: dotnet run --project src/App` |
| C/C++ | `Makefile` | `dev: cmake -Bbuild && cmake --build build && ./build/app` |
| Unity / Unreal | `Makefile` | 没有 CLI 运行，改为 `build: Unity -batchmode -quit -projectPath .`；这类项目 `run` 维度本来就不参与评分 |

---

## verify 低 → 让单文件测试三十秒能跑完

**症状**：改完只能跑全量，或者干脆没有测试。agent 开始"看起来对了就交"。

**处方**：先解决**单文件**，不是先解决覆盖率。

```json
"scripts": {
  "test": "vitest run",
  "t:one": "vitest run --reporter=dot"
}
```
```bash
# 用法：npm run t:one -- src/foo.test.ts
```

```makefile
# Python
t:
	pytest -q $(F)
# 用法：make t F=tests/test_user.py
```

没有测试的项目，**别先写测试，先写一条 smoke**：

```bash
# scripts/smoke.sh —— 三十行以内，只验「服务能起、接口能通」
set -e
npm run dev & sleep 5
curl -sf localhost:3000/api/health || (echo "服务没起来"; exit 1)
kill %1
```

**验收**：`verify` ≥ 60。真实标准：改一个文件，到知道对不对，**< 30 秒**。

**成本**：有测试框架 1 小时；没有的话 smoke 脚本 2 小时。
**什么时候别做**：项目本身是探索性的、代码天天推翻重写。这时测试是负债。

---

## context 低 → 写 AGENTS.md，但别写成项目介绍

**这是最容易做错的一条。** 项目介绍（「本项目使用 Next.js + Prisma」）agent 三十秒能自己读出来，写进去纯属加税。

### 该写什么：反直觉事实 + 不可逆护栏

挖掘方法，按命中率排序：

| 去哪找 | 找什么 | 例子 |
|---|---|---|
| 最近 10 次 hotfix / 线上事故 | 为什么会挂 | 「改 schema 必须同时改 `001.sql` 和 `prisma/schema.prisma`，否则线上会挂」 |
| 被注释掉的代码、`_deprecated` 目录 | 为什么不敢删 | 「`src/legacy/` 还在生产用，被 cron 调用，别删」 |
| 看起来没用但确实被调用的模块 | 谁在调 | 「`utils/sync.ts` 看起来没引用，是 webhook 入口」 |
| 一个改动要同时动两处的地方 | 隐式耦合 | 「加一个字段要改 3 个地方：schema / DTO / 前端 types」 |
| 本地能跑线上不行的差异 | 环境陷阱 | 「测试不能连真实库跑，会清表」 |
| 团队黑话 | 语义 | 「『同步』在这个项目里指全量覆盖，不是增量」 |

### 模板（80 行以内）

```markdown
# 项目名

## 一条命令起环境
`make dev` → localhost:3000。缺 `.env` 会自动从 example 复制。

## 反直觉的地方
- 改 schema 必须同时改 `migrations/001.sql` 和 `prisma/schema.prisma`
- `src/legacy/` 还在生产用（cron 调用），别删
- 测试默认走 fake db，连真实库会清表

## 改完怎么验
`npm run t:one -- <file>`，不要跑全量。

## 不要碰
- `deploy/` 下的配置由运维维护，改了会被覆盖
```

**验收**：`context` ≥ 70，信号密度 ≥ 25%。
真实标准：**一个新来的 agent 读完这 80 行，不会犯那 3 个必犯的错。**

**成本**：2 小时（挖事实的时间远大于写的时间）。
**什么时候别做**：项目还没稳定。事实每周都在变，写了就是负债。

---

## docs 低 → 三份文档，多一份都别写

**症状**：没有文档，或者有一堆没人维护的文档。

**处方**：只写三份，且都要有索引指进去。

```
docs/
  ARCHITECTURE.md   ← 分层 + 边界 + 数据流。一张图 + 每层一句话
  DATA-MODEL.md     ← 表 / 字段语义 / 关系。比 schema dump 多一层「为什么这么设计」
  RUNBOOK.md        ← 起环境 / 排障 / 发布
```

`README.md` 里必须有这三行的索引：

```markdown
- [架构](docs/ARCHITECTURE.md)
- [数据模型](docs/DATA-MODEL.md)
- [运维手册](docs/RUNBOOK.md)
```

**RUNBOOK 有个硬规矩**：能从 CLI 拿到的，不要写进文档。文档会腐烂，命令不会。

**验收**：`docs` ≥ 70。真实标准：agent 遇到"这个字段什么意思"，能在 **1 次跳转**内查到。

**成本**：每份 1–2 小时。
**什么时候别做**：项目 < 5000 行。这时候代码本身就是最好的文档。

---

## ops 低 → 三条命令，不要建框架

**症状**：什么都要现拼命令行，agent 每次都在猜。

**处方**：一个入口，三条子命令，做到极致再扩。

| 命令 | 替代掉 | 实现要点 |
|---|---|---|
| `x up` | 「不知道怎么起项目」 | 内部就是 `make dev`，但帮你处理 .env / 端口占用 |
| `x t <file>` | 「跑全量要 8 分钟」 | 透传单文件测试 |
| `x db desc <table>` | 「去线上看看表结构」 | 输出列名+类型+可空+默认值，附 5 行脱敏样例 |

**给 agent 用的 CLI 和给人用的不是一个东西**：

```bash
# 错误：给人看
$ x db desc users
┌────────┬──────────┬──────┐
│ 字段   │ 类型     │ 可空 │   ← 框线、对齐全是浪费的 token
└────────┴──────────┴──────┘

# 正确：给 agent 看
$ x db desc users --json
{"table":"users","rows":128430,"cols":[
  {"name":"id","type":"bigint","null":false,"pk":true},
  {"name":"email","type":"varchar(255)","null":false,"uniq":true}]}
```

四条硬要求：**默认 JSON**、**默认截断**（超 50 行给摘要 + 「用 --filter 缩小」）、**错误带下一步**（「表不存在，可用：users, orders」）、**写操作默认拒绝**（要 `--yes`，且先打印影响行数）。

**验收**：`ops` ≥ 60。真实标准：agent 连续用三条命令**不用查 `--help`**。
**成本**：半天。
**什么时候别做**：项目只有一个人、一个语言、一条命令。直接写进 AGENTS.md 更快。

---

## guard 低 → 四件事，按顺序做

1. `.env.example` —— 空值也行，**列全 key**。这一步同时给 `run` 加分。
2. `.gitignore` 里加 `.env` —— 一行，防误提交。
3. 有数据库的，migration 目录用工具管（alembic / prisma / knex），**不要手写 SQL 改线上**。
4. 危险命令加 wrapper：`x db query` 默认只读，写操作要 `--yes`。

**验收**：`guard` ≥ 60。
**成本**：1 小时。
**什么时候别做**：本地玩具项目，没有真实数据。

---

## fresh 低 → 要么更新，要么删

**症状**：文档落后三个月以上，内容已经和代码对不上。

**处方**：**不要"更新一下"，先判断这份文档还该不该存在。**

| 情况 | 动作 |
|---|---|
| 内容仍有效，只是没跟上 | 更新 + 在文首加 `<!-- 最后验证: 2026-12-01 -->` |
| 内容已失效且没人看 | **删掉**。过期文档比没有更糟 |
| 内容部分有效 | 拆开，保留有效的部分，删掉过期的 |

文件头的验证日期是有用的：CI 或体检脚本可以读它，超过 180 天报警。没有这个机制，文档会安静地腐烂。

**验收**：`fresh` ≥ 70。
**成本**：判断 10 分钟，执行 1 小时。
**什么时候别做**：项目还在频繁改动期，等形态稳定再写。

---

## context 已经写长了 → 按「不说会不会做错」砍

**症状**：AGENTS.md 三百行，什么都往里塞，agent 反而更糊涂。

这不是"内容不够"，是**负资产**。判断标准不是"这条重不重要"，是：

> **这句话如果不说，agent 会做错，而且不会自己发现吗？**

按这个标准过一遍，删除顺序：

| 先删什么 | 为什么 |
|---|---|
| 技术栈介绍（「本项目使用 Next.js + Prisma」） | 三十秒能自己读出来 |
| 「应该 / 建议 / 尽量」开头的句子 | 模型本来就懂，占篇幅不提供信息 |
| 大段代码块 | 代码会变、文档不会跟着变。改成一行路径 |
| 已经失效的路径 | 要么修，要么整段删 |
| 详细操作步骤 | 移到 docs，或者做成 Makefile target |

一般能砍掉三分之二。砍完剩下的，才是这个项目真正的知识。

**验收**：行数 < 150 且 `context` ≥ 70。
**成本**：一小时。
**什么时候别做**：行数在 120 以内就别动了，收益不抵风险。

---

## 数据通道低 → 建一个只读入口

**症状**：有生产库，agent 要查一条数据，只能自己翻 `.env` 拼连接串直连。

这个状态下，一次 `UPDATE` 就是事故——而它甚至不是故意的，只是它不知道那里只能读。

**处方**：一个脚本 + 一个只读账号 + 一行文档。

```bash
#!/bin/sh
# scripts/query.sh —— 唯一的查询入口
set -e
[ -z "$DB_READONLY_URL" ] && { echo "缺 DB_READONLY_URL，见 .env.example"; exit 1; }
psql "$DB_READONLY_URL" -v ON_ERROR_STOP=1 -c "$1" | head -50
```

```makefile
query:
	@./scripts/query.sh "$(Q)"
```

```bash
# .env.example
DB_READONLY_URL=postgres://readonly_user:***@host/db
```

```
## 查数据（写进 AGENTS.md）
用 `make query Q="select ..."`，只读账号。不要直连生产库。
```

三个要点，缺一不可：

1. **只读账号是数据库层面限权**，不是靠约定。约定拦不住模型。
2. **默认截断**（`head -50`），否则一次 `select *` 就把上下文灌满。
3. **写进 AGENTS.md 一行**，否则 agent 不知道有这个入口，还是会自己拼。

**验收**：`guard` ≥ 70，报告里「有数据库，但没有查询入口」这条红旗消失。
**成本**：半小时（不含申请只读账号的时间）。
**什么时候别做**：项目不碰真实数据，或者纯本地开发库。

---

## agent 护栏 → 规则写进配置，不写进文档

**症状**：AGENTS.md 里写了「不要强推」「改完要跑类型检查」，agent 照样忘。

文档是约定，配置是强制。能用配置拦的，就别只写在文档里。

### 1. 一份正本

AGENTS.md 是正本（Codex、Cursor 等都读它）。CLAUDE.md 只留一行：

```
@AGENTS.md
```

两份各写各的，换个工具 agent 就拿到另一套规则。

### 2. hooks：改完自动检查

`.claude/settings.json`，提交进仓库，全组共用：

```json
{
  "hooks": {
    "PostToolUse": [{"matcher": "Edit|Write",
      "hooks": [{"type": "command", "command": "make check-fast"}]}]
  },
  "permissions": {
    "deny": ["Read(./.env)", "Read(./.env.*)", "Bash(git push --force:*)", "Bash(rm -rf:*)"]
  }
}
```

hook 命令必须**几秒内**跑完（只查改动的文件），慢了 agent 每改一次都要等。全量检查留给 `make check`。

### 3. 项目 skill：固化多步流程

每次都要重新解释的流程（发版、加一个接口、改表），写成 `.claude/skills/<名字>/SKILL.md`。和 AGENTS.md 的区别：

| 放哪 | 内容 | 加载时机 |
|---|---|---|
| AGENTS.md | 每次都要知道的坑和禁令 | 每轮都加载 |
| 项目 skill | 某类任务的完整步骤 | 用到时才加载 |

所以长流程放 skill，AGENTS.md 只留一行「发版走 release skill」。这样 AGENTS.md 不会越写越长。

**验收**：guard 证据出现「agent hooks」「拒绝规则」，ops 证据出现「项目 skills」。
**成本**：1 小时。
**什么时候别做**：项目只有你一个人偶尔改，hook 带来的等待比收益大。

---

## 补完之后的下一步

分数上 85 之后，边际收益断崖下降。**别继续刷分**，去做这两件事：

1. **特性地图**：每个用户可见行为一条，带可执行配方 + 证据。这是唯一能让 agent 自己证明「用户能用」的机制。
2. **失败样本集**：把 agent 犯过的错收起来，十条就够。这比写更多文档有价值得多。
