# 评分细则

## 为什么不做 checklist

「文件在不在」是最好测的，也是最没用的。有 `AGENTS.md` 但里面写着「本项目使用 React + TypeScript」，跟没有完全一样——agent 三十秒能自己读出来，你只是给它每轮加了两百 token 的税。

所以每个维度都过两道闸：**存在性 + 有效性**。有效性只能靠启发式，宁可保守——**分数虚高比分数虚低危险**，因为虚高会让你以为不用管了。

---

## 七个维度

### run · 25% · 一条命令能不能起来

测的是：agent 想「跑一下看看」，要几步。

| 满分长相 | 扣分点 |
|---|---|
| `npm run dev` / `make dev` / `docker compose up` 之一写在脚本声明里 | 只有 README 散文（「先装依赖，再启动」）→ 不加分，agent 得自己拼 |
| 有 `.env.example` 说明缺什么参数 | script 内容是 `echo "no test"` / `exit 1` 这类占位 → 视为不存在 |
| 有 lock 文件，装依赖是确定的 | 有 compose 但没 `.env.example` → 起不来，照样低分 |

**这个维度会撒谎**：脚本声明存在 ≠ 真能跑。可能挂了别人的镜像、可能私有依赖需要登录。所以 `run` 分高只代表「有入口」，第一次必须人肉验一次。

### verify · 20% · 改完三十秒能不能知道对不对

满分：**单文件能跑**（`pytest tests/x.py`、`vitest run src/x.test.ts`），外加 lint/typecheck。

为什么强调「单文件」：跑全量要 8 分钟，agent 一天跑 20 次就是 160 分钟，而且每次都要等——它会开始偷懒，改成"看起来对了就交"。**这比不会改更糟。**

### context · 15% · 常驻上下文里有多少条是真知识

核心指标是**信号密度**：

```
信号密度 = 命中「事故词 + 禁令词」的行数 / 非空行数
```

命中的词：注意 / 务必 / 不要 / 必须 / 否则 / 会挂 / 踩过 / 坑 / legacy / must not / never / otherwise / gotcha……

理由很直接：模板化的项目介绍人人都会写，**「改 schema 必须同时改 A 和 B，否则线上会挂」只有踩过的人才写得出来**。密度低于 10% 基本就是模板。

辅助判据：**具体路径引用次数**（`src/legacy/`、`prisma/schema.prisma`）。模板里通常一个都没有。

长度也有讲究：20–150 行是甜区，超过 200 行开始给每轮加税，低于 15 行大概率漏了关键护栏。

### docs · 15% · 有没有「查什么去哪」的索引

满分：README 有实质内容 + `docs/` 里有架构或数据模型文档 + **有索引**（README 或 `docs/index.md` 链到具体文档）。

索引是硬要求。**没有索引的 docs 等于不存在**——agent 不知道去哪个文件查，只能全文 grep，那就退化成探索成本了。

### ops · 10% · 有没有统一入口

`Makefile` / `justfile` / `Taskfile` / `bin` 字段 / 4 个以上 npm scripts。

这是「把 N 步压成 1 步」的载体。工具选择成本是真实的：每多一个入口，agent 就多一次「我该用哪个」的判断。

### guard · 10% · 出错能不能回来

`.env.example` + `.gitignore` 挡住 `.env` + migration 目录 + CI/hooks。

测的不是"规范"，是**不可逆操作有没有护栏**。缺 `.gitignore` 里那行 `.env`，一次误提交就是事故。

### fresh · 5% · 文档比代码旧多少

文档 mtime 与最新源码 mtime 的差值：≤30 天 100 分，≤90 天 70，≤180 天 40，更久 10。

权重低，但意义最重——**这是唯一能识别「负资产」的维度**。一份落后半年的架构文档不是"差一点"，它会主动给出错误指引，比没有更糟。

---

## Gate 规则（总分不只看加权）

```
run < 40  或  verify < 40  →  总分上限压到 60
```

理由：这两维是**能力前提**。起不来、验不了，其他维度分数再高都是纸面——文档写得再好，agent 改完也没法确认对不对。

加权平均会把这个事实抹平：一个 run=0、docs=100 的项目会被算成「还不错」，这是自欺。木桶效应必须显式表达出来。

**例外**：`static`（纯静态页）和 `docs-only` 不设 gate；`script-collection`（一堆脚本）阈值放宽到 30，因为这类项目本来就没有统一的启动约定。

---

## 分档

| 分数 | 档位 | 含义 |
|---|---|---|
| 85+ | 成熟 | agent 能独立干活，人只需要 review |
| 70–84 | 可用 | 能干活，但每次都要人补一句话 |
| 50–69 | 欠账 | 能改，但验证不了，靠猜 |
| 30–49 | 裸奔 | 改一处崩一处，agent 会开始编 |
| <30 | 不可用 | 不建议让 agent 碰 |

---

## 类型适用性（不是所有项目都该用同一把尺）

同一个 run 满分标准套在 Unity 和 Next.js 上就是错的。所以先认类型，再按类型调整。

### 能识别的类型

| 类型 | 识别依据 | 说明 |
|---|---|---|
| `web-app` | next / nuxt / vite / astro / svelte-kit / gatsby | 有前端框架依赖 |
| `node-service` / `node-cli` / `node-lib` | express / fastify / nest / `bin` 字段 / 其他 | |
| `py-service` / `py-lib` / `py-script` | fastapi / django / flask + pytest 声明 | 依赖不在 pyproject 时会扫 import |
| `go` `rust` `jvm` `ruby` `php` `elixir` `haskell` `ocaml` `julia` `r` `lua` `dotnet` `deno` | 对应构建文件 | |
| `native` | Package.swift / xcodeproj / CMakeLists / vcpkg | Swift、C/C++、OC |
| `mobile` | pubspec.yaml / android + gradlew | Flutter、Android |
| `game` | project.godot / ProjectSettings / `.uproject` | Godot、Unity、Unreal |
| `static` | 有 index.html、几乎无源码 | 静态页 |
| `content` | 只有 md、或只有 SKILL.md | 笔记库、文档仓库 |
| `data` | 多个 ipynb / csv / parquet | 分析项目 |
| `unknown` | 认不出 | 多半不是软件项目，排到报告末尾 |

### 不参与的维度

有些维度对这些类型天生不成立，硬算进去是系统性误判——一个笔记库不该因为「没有启动命令」被扣分。

| 类型 | 剔除的维度 |
|---|---|
| `content` / `docs-only` / `design` | run、verify |
| `static` / `data` / `game` | run |

剔除后**剩余权重重归一**，不是简单置零。所以一个结构良好的笔记库仍然能拿到 70+。

### 门槛的例外

- `game`：run 阈值降到 0。Unity / Unreal 的「运行」是打开编辑器，CLI 天然起不来，不该拿这个卡它。
- `*-script` / `script-collection`：run 阈值 25、verify 阈值 30。脚本集合本来就没有统一的启动约定。
- `gate_exempt_kinds` 里的类型不设 gate。

---

## 可配置

`--config cfg.json` 覆盖默认值，只写要改的键：

```json
{
  "weights": {"run": 30, "verify": 25, "context": 15, "docs": 15, "ops": 5, "guard": 5, "fresh": 5},
  "gate": {"run": 50, "verify": 50, "cap": 55},
  "gate_exempt_kinds": ["static", "content", "unknown"],
  "ignore_dirs": ["node_modules", ".git", "my_vendor"],
  "max_files": 20000
}
```

什么时候该改：

| 想改什么 | 理由 |
|---|---|
| 调高 `run` 权重 | 团队里 agent 的主要用途是「跑起来验证」，不是写新功能 |
| 降 `verify` 权重 | 项目是探索性的，测试成本高于收益 |
| 加 `ignore_dirs` | 有自建的 vendor 目录 / 生成代码目录 |
| 调 `max_files` | 报告里出现 `*` 标记（扫描被截断） |

---

## 已知误判（看分数时必须带着这几条）

| 误判 | 表现 | 怎么处理 |
|---|---|---|
| 脚本存在但跑不起来 | run 虚高 | 第一次人肉验一次，之后把「已知起不来」写进 AGENTS.md |
| 私有依赖需登录 | run 虚高 | 同上 |
| 新项目 fresh 虚高 | 总分偏高 | 项目 < 1 个月时，fresh 不作数 |
| **git clone 后 mtime 全被重置** | fresh 完全失真（全部显示"同步"） | 刚 clone 的仓库先 `git log` 看一眼真实活跃度；这个维度只对长期在本地演进的目录可信 |
| 游戏项目 verify 恒低 | Unity / Unreal 没有顺手可跑的测试 | `game` 已剔除 run 维度，但 verify 仍按实际能力算——没有测试框架就该低分 |
| C/C++ 项目 run 偏低 | 没有统一的启动约定 | 有 CMake 但没写 `make run` 是常态，看 `verify` 更有意义 |
| 被当成项目的噪声目录 | 目录里有 3 个 .sh 就被认成项目 | 看 `kind`，`unknown` 的已经排到末尾；`--exclude` 可以点名排除 |
| 一个目录里套了多个项目 | 只报最外层那个 | 用 `--depth` 加大，或直接 `--root` 指到子目录 |
| monorepo 重复统计 | 项目数虚多 | 只用 `--top` 看最差的几个 |
| 类型识别错 | 维度权重失配 | 看报告里的 `kind`，不对就 `--only` 单独看 |
