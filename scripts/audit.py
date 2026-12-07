#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""project-base-audit · 项目基座扫描器

测的不是「文件在不在」，是「agent 在这个项目里要跑几次冤枉路」。

    python audit.py --root ~/code
    python audit.py --root ~/code --top 5 --format md
    python audit.py --root ~/code --json r.json --config my.json
"""

import argparse
import copy
import fnmatch
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from html_report import render_html
except Exception:          # html_report.py 缺失时降级，不影响其他格式
    render_html = None

VERSION = "1.7.0"

# ---------------------------------------------------------------- 默认配置

DEFAULT_CONFIG = {
    "ignore_dirs": [
        "node_modules", ".git", ".hg", ".svn", "__pycache__", ".venv", "venv",
        "env", ".env.d", "dist", "build", "target", ".next", ".nuxt", ".cache",
        "vendor", "Pods", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
        "coverage", ".nyc_output", ".idea", ".vscode", ".vs", ".turbo", "out",
        ".gradle", "obj", "bin", ".svelte-kit", ".parcel-cache", "DerivedData",
        ".dart_tool", "build", ".serverless", "bower_components", "jspm_packages",
        ".yarn", ".pnp", "Library", "Temp", "Logs", "Obj", ".ccls-cache",
        ".angular", ".terraform", "Pods", "Carthage", "htmlcov", ".eggs",
    ],
    "weights": {
        "run": 25, "verify": 20, "context": 15, "docs": 15,
        "ops": 10, "guard": 10, "fresh": 5,
    },
    "gate": {
        "run": 40,
        "verify": 40,
        "cap": 60,
        "script_collection_run": 25,
        "script_collection_verify": 30,
    },
    "gate_exempt_kinds": [
        "static", "docs-only", "content", "data", "unknown", "design",
    ],
    "max_files": 8000,
    "depth": 3,
}

DIM_LABELS = {
    "run": "可运行", "verify": "可验证", "context": "常驻上下文",
    "docs": "事实可查", "ops": "操作面", "guard": "护栏", "fresh": "新鲜度",
}

GATE_LABELS = {"run": "起不来", "verify": "验不了"}

# 某些项目类型天生不需要某些维度，硬算进去就是系统性误判：
# 笔记库不需要「启动命令」，静态页不需要「跑测试」。
DIM_NOT_APPLICABLE = {
    "static": {"run"},
    "docs-only": {"run", "verify"},
    "content": {"run", "verify"},
    "data": {"run"},
    "design": {"run", "verify"},
    "game": {"run"},
}

# 项目根标记（任一命中即视为项目）
PROJECT_MARKERS = {
    # 通用
    ".git", "package.json", "pyproject.toml", "setup.py", "setup.cfg",
    "requirements.txt", "Pipfile", "go.mod", "Cargo.toml", "pom.xml",
    "build.gradle", "build.gradle.kts", "build.sbt", "Gemfile", "composer.json",
    "mix.exs", "stack.yaml", "dune-project", "DESCRIPTION", "CMakeLists.txt",
    "meson.build", "configure.ac", "platformio.ini", "vcpkg.json",
    "deno.json", "deno.jsonc", "Package.swift", "pubspec.yaml",
    "project.godot", "ProjectSettings", "Makefile", "makefile", "GNUmakefile",
    "*.cabal", "*.rockspec", "*.csproj", "*.fsproj", "*.sln", "*.uproject",
    "*.xcodeproj", "*.xcworkspace", "*.slnx",
}

# 常驻上下文候选（agent 指令文件）
AGENT_FILES = (
    "AGENTS.md", "CLAUDE.md", "GEMINI.md", "QWEN.md", "CODEX.md",
    "llms.txt", "LLMS.md", "CONVENTIONS.md", "AIDER_CONVENTIONS.md",
    ".cursorrules", ".windsurfrules", ".clinerules", ".roorules", ".aiderules",
    ".rules", ".goosehints",
    ".github/copilot-instructions.md",
    ".junie/guidelines.md",
    ".continue/rules.md",
)

# 目录形态的规则集合（内容合并后当一个文件看）
AGENT_DIRS = (
    ".cursor/rules", ".windsurf/rules", ".amazonq/rules",
    ".continue/rules", ".clinerules", ".github/instructions",
)

SIGNAL_RE = re.compile(
    r"(注意|务必|不要|别删|禁止|否则|会挂|会丢|会炸|必须|切记|踩过|事故|坑|"
    r"must not|must never|do not|don't|never |otherwise|careful|gotcha|"
    r"beware|legacy|deprecated|DO NOT|NEVER|breaking|workaround|do NOT)",
    re.IGNORECASE,
)

BOILERPLATE_RE = re.compile(
    r"(这是一个|本项目是用|本项目使用|This project is|This is a|built with|"
    r"技术栈|tech stack)",
    re.IGNORECASE,
)

# 说教式表述：教模型怎么当程序员，模型本来就懂。
# 这些句子占了篇幅，但不提供任何这个项目独有的信息。
LECTURE_RE = re.compile(
    r"(你应该|应当|建议你|建议使用|尽量|最好|请注意保持|保持良好|保持一致|"
    r"遵循以下|养成|切记要|should |make sure to|be sure to|consider |"
    r"try to |best practice|prefer |remember to|don't forget to|"
    r"keep in mind)",
    re.IGNORECASE,
)

# 提取反引号里的路径引用，用来验证文档是否还在说真话
PATH_IN_BACKTICK_RE = re.compile(r"`([^`\n]{2,120})`")

PLACEHOLDER_RE = re.compile(
    r"(no test specified|echo\s+[\"'].*(no|not).*test|exit\s+1|"
    r"echo\s+\"Error|^TODO$|not implemented|placeholder)",
    re.IGNORECASE,
)

SRC_EXTS = {
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs",
    ".java", ".kt", ".kts", ".scala", ".rb", ".php", ".cs", ".fs", ".vb", ".c",
    ".cc", ".cpp", ".cxx", ".h", ".hpp", ".m", ".mm", ".swift", ".dart",
    ".ex", ".exs", ".erl", ".hs", ".ml", ".mli", ".jl", ".r", ".lua", ".vue",
    ".svelte", ".astro", ".sql", ".sh", ".bash", ".zsh", ".ps1", ".gdscript",
    ".gd", ".lisp", ".clj", ".zig", ".nim", ".sol",
}

ENTRY_NAMES = {
    "main.py", "app.py", "run.py", "start.py", "cli.py", "__main__.py",
    "index.js", "index.ts", "main.js", "main.ts", "main.go", "main.rs",
    "run.sh", "start.sh", "dev.sh", "up.sh", "index.html", "manage.py",
    "app.js", "server.js", "server.ts", "main.c", "main.cpp", "Program.cs",
    "main.swift", "index.php", "Main.java",
}

TEST_GLOBS = (
    "test_*.py", "*_test.py", "*_test.go", "*.test.ts", "*.test.tsx",
    "*.test.js", "*.test.jsx", "*.spec.ts", "*.spec.tsx", "*.spec.js",
    "*_spec.rb", "*_test.rb", "*Test.java", "*Tests.cs", "*_test.exs",
    "*_test.dart", "*.feature",
)

# 兜底：没标记但有源码时，按主语言归类
EXT_KIND = {
    ".py": "py", ".ts": "js", ".tsx": "js", ".js": "js", ".jsx": "js",
    ".go": "go", ".rs": "rust", ".java": "jvm", ".kt": "jvm", ".scala": "jvm",
    ".rb": "ruby", ".php": "php", ".cs": "dotnet", ".fs": "dotnet",
    ".c": "native", ".cc": "native", ".cpp": "native", ".h": "native",
    ".swift": "native", ".m": "native", ".dart": "mobile", ".ex": "elixir",
    ".hs": "haskell", ".jl": "julia", ".r": "r", ".lua": "lua", ".gd": "game",
}


# ---------------------------------------------------------------- 基础工具

def merge_config(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def read_text(path: Path, limit: int = 400_000) -> str:
    try:
        with open(path, "rb") as f:
            raw = f.read(limit)
    except (OSError, ValueError):
        return ""
    if not raw:
        return ""
    for enc in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def read_json(path: Path):
    if not path.is_file():
        return None
    txt = read_text(path, 4_000_000)
    if not txt.strip():
        return None
    try:
        return json.loads(txt)
    except Exception:
        # package.json 允许注释的变体：剥掉行注释再试一次
        try:
            stripped = re.sub(r"^\s*//.*$", "", txt, flags=re.MULTILINE)
            stripped = re.sub(r",(\s*[}\]])", r"\1", stripped)
            return json.loads(stripped)
        except Exception:
            return None


def mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def find_first(base: Path, names):
    for n in names:
        p = base / n
        if p.is_file():
            return p
    return None


def parse_make_targets(text: str):
    return set(re.findall(r"^([A-Za-z0-9_.\-]+)\s*:(?!=)", text, re.MULTILINE))


def human(n):
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)


# ---------------------------------------------------------------- 单次遍历

class Profile:
    """一次 os.walk 收集全部维度要的事实，避免七个维度各遍历一遍。"""

    def __init__(self, path: Path, max_files: int, ignore: set):
        self.path = path
        self.rels = []          # 相对路径（posix 风格）
        self.ext = Counter()
        self.top_names = set()
        self.top_src = 0
        self.newest_src = 0.0
        self.newest_any = 0.0
        self.md_count = 0
        self.truncated = False
        self.errors = 0
        self._scan(max_files, ignore)

    def _scan(self, max_files, ignore):
        n = 0
        for cur, dirs, files in os.walk(self.path, onerror=self._onerr):
            cur_p = Path(cur)
            # 保留 .github/.claude/.codex 等 agent 与 CI 配置目录，只跳过真正的
            # Git 元数据目录。此前 `startswith(".git")` 会把 `.github` 一起丢掉。
            dirs[:] = [d for d in dirs if d not in ignore and d != ".git"]
            rel_dir = os.path.relpath(cur, self.path).replace("\\", "/")
            if rel_dir == ".":
                depth = 0
                self.top_names.update(dirs)
            else:
                depth = rel_dir.count("/") + 1
            for fn in files:
                if n >= max_files:
                    self.truncated = True
                    return
                n += 1
                suffix = os.path.splitext(fn)[1].lower()
                self.ext[suffix] += 1
                rel = fn if depth == 0 else f"{rel_dir}/{fn}"
                self.rels.append(rel)
                if depth == 0:
                    self.top_names.add(fn)
                    if suffix in SRC_EXTS:
                        self.top_src += 1
                if suffix == ".md":
                    self.md_count += 1
                t = mtime(cur_p / fn)
                if t > self.newest_any:
                    self.newest_any = t
                if suffix in SRC_EXTS and t > self.newest_src:
                    self.newest_src = t

    def _onerr(self, _e):
        self.errors += 1

    def has(self, *names):
        return any((self.path / n).exists() for n in names)

    def count_matching(self, globs, cap=99):
        n = 0
        for rel in self.rels:
            base = rel.rsplit("/", 1)[-1]
            if any(fnmatch.fnmatch(base, g) for g in globs):
                n += 1
                if n >= cap:
                    break
        return n

    def files_named(self, names, cap=200):
        """返回仓库内指定 basename 的文件，供根仓库聚合子项目证据。"""
        wanted = set(names)
        out = []
        for rel in self.rels:
            if rel.rsplit("/", 1)[-1] in wanted:
                out.append(self.path / rel)
                if len(out) >= cap:
                    break
        return out

    @property
    def main_lang(self):
        best, best_n = "", 0
        for ext, c in self.ext.items():
            if ext in EXT_KIND and c > best_n:
                best, best_n = EXT_KIND[ext], c
        return best


# ---------------------------------------------------------------- 项目发现

def quick_probe(p: Path):
    """只看顶层，够判断「这是不是一个项目」。"""
    names, src, md = set(), 0, 0
    try:
        with os.scandir(p) as it:
            for e in it:
                names.add(e.name)
                try:
                    if e.is_file():
                        sfx = os.path.splitext(e.name)[1].lower()
                        if sfx in SRC_EXTS:
                            src += 1
                        elif sfx in (".md", ".mdx"):
                            md += 1
                except OSError:
                    pass
    except (OSError, ValueError):
        return None, 0, 0
    return names, src, md


def is_project(names, src, md=0) -> bool:
    if not names:
        return False
    for m in PROJECT_MARKERS:
        if "*" in m:
            if any(fnmatch.fnmatch(n, m) for n in names):
                return True
        elif m in names:
            return True
    if any(n in ENTRY_NAMES for n in names):
        return True
    # 代码在子目录里、顶层只有说明文件的小工具 / skill 目录
    if (names & {"scripts", "src", "bin", "app", "lib"}) and \
            (names & {"README.md", "SKILL.md", "README.rst", "readme.md"}):
        return True
    if md >= 8 and src == 0:
        return True          # 纯内容仓库（笔记库 / 文档站源）
    return src >= 3


def discover(root: Path, max_depth: int, ignore: set, include_nested: bool = False):
    """发现扫描对象。

    一个仓库根目录通常包含 backend、frontend、tests、scripts 等目录。
    默认把已经确认是项目的 root 当成一个整体，避免把这些工作目录重复列成
    独立项目。需要审计 monorepo 内部包时，调用方显式打开 include_nested。
    """
    root = root.resolve()
    found = []
    names, src, md = quick_probe(root)
    root_is_project = is_project(names, src, md)
    if root_is_project:
        found.append(root)
        if not include_nested:
            return found

    for cur, dirs, _files in os.walk(root, onerror=lambda e: None):
        p = Path(cur)
        rel = os.path.relpath(p, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if depth >= max_depth:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in ignore and not d.startswith(".")]
        if depth == 0:
            continue
        n2, s2, m2 = quick_probe(p)
        if is_project(n2, s2, m2):
            found.append(p)
            dirs[:] = []

    seen, out = set(), []
    for p in found:
        try:
            key = os.path.normcase(str(p.resolve()))
        except OSError:
            key = os.path.normcase(str(p))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return sorted(out)


# ---------------------------------------------------------------- 类型识别

def detect_kind(prof: Profile) -> str:
    p, names = prof.path, prof.top_names
    ext = prof.ext

    # 游戏引擎
    if "project.godot" in names:
        return "game"
    if "ProjectSettings" in names or any(n.endswith(".uproject") for n in names):
        return "game"
    if "Assets" in names and "Library" in names:
        return "game"

    # 移动 / 原生
    if "pubspec.yaml" in names:
        return "mobile"
    if "android" in names and ("gradlew" in names or "app" in names):
        return "mobile"
    if "Package.swift" in names or any(
            n.endswith((".xcodeproj", ".xcworkspace")) or n == "Podfile" for n in names):
        return "native"

    # JS / TS 生态
    if "package.json" in names:
        pkg = read_json(p / "package.json") or {}
        deps = {}
        for k in ("dependencies", "devDependencies", "peerDependencies"):
            if isinstance(pkg.get(k), dict):
                deps.update(pkg[k])
        keys = set(deps.keys())
        if keys & {"next", "nuxt", "@sveltejs/kit", "astro", "gatsby",
                   "react-scripts", "@remix-run/react", "vite"}:
            return "web-app"
        if keys & {"express", "fastify", "koa", "@nestjs/core", "hono", "hapi", "@hapi/hapi"}:
            return "node-service"
        if pkg.get("bin"):
            return "node-cli"
        if keys & {"electron", "react", "vue", "svelte", "solid-js"}:
            return "node-lib"
        return "node-lib"

    if "deno.json" in names or "deno.jsonc" in names:
        return "deno"

    # Python
    py_marker = names & {"pyproject.toml", "setup.py", "requirements.txt", "Pipfile", "tox.ini"}
    if py_marker or ext.get(".py", 0) >= 3:
        blob = (read_text(p / "pyproject.toml") + read_text(p / "requirements.txt")
                + read_text(p / "setup.py")).lower()
        blob += " " + scan_py_imports(prof)
        if any(k in blob for k in ("fastapi", "django", "flask", "starlette",
                                   "tornado", "aiohttp", "uvicorn", "gunicorn",
                                   "streamlit", "gradio", "dash")):
            return "py-service"
        if "pytest" in blob:
            return "py-lib"
        if ext.get(".ipynb", 0) >= 1:
            return "data"
        return "py-script"

    # 其他语言
    simple = [
        ("go.mod", "go"), ("Cargo.toml", "rust"),
        ("pom.xml", "jvm"), ("build.gradle", "jvm"), ("build.gradle.kts", "jvm"),
        ("build.sbt", "jvm"), ("Gemfile", "ruby"), ("composer.json", "php"),
        ("mix.exs", "elixir"), ("stack.yaml", "haskell"), ("dune-project", "ocaml"),
        ("Project.toml", "julia"), ("DESCRIPTION", "r"), ("platformio.ini", "embedded"),
        ("vcpkg.json", "native"), ("CMakeLists.txt", "native"), ("meson.build", "native"),
    ]
    for marker, kind in simple:
        if marker in names:
            return kind
    if any(n.endswith(".csproj") or n.endswith(".sln") or n.endswith(".slnx") for n in names):
        return "dotnet"
    if any(n.endswith((".cabal", ".rockspec", ".nimble")) for n in names):
        return "haskell"

    # 内容 / 数据
    if ext.get(".ipynb", 0) >= 1:
        return "data"
    if ext.get((".csv"), 0) + ext.get(".parquet", 0) + ext.get(".xlsx", 0) >= 3:
        return "data"
    if "index.html" in names and ext.get(".js", 0) + ext.get(".css", 0) <= 3:
        return "static"
    if "index.html" in names:
        return "static"
    if prof.md_count >= 3 and prof.main_lang == "":
        return "content"
    if "SKILL.md" in names:
        return "content"
    if any(n in names for n in ("figma-export", "design", "assets")) and prof.main_lang == "":
        return "design"

    # 兜底：按主语言归类，认不出就 unknown
    lang = prof.main_lang
    if lang:
        return f"{lang}-script" if lang not in ("js",) else "script-collection"
    return "unknown"


def scan_py_imports(prof: Profile, limit: int = 40) -> str:
    out, seen = [], 0
    for rel in prof.rels:
        if not rel.endswith(".py"):
            continue
        f = prof.path / rel
        for ln in read_text(f, 20_000).splitlines()[:80]:
            s = ln.strip()
            if s.startswith(("import ", "from ")):
                out.append(s.lower())
        seen += 1
        if seen >= limit:
            break
    return " ".join(out)


# ---------------------------------------------------------------- 七个维度

def check_run(prof: Profile):
    """能不能一条命令把最小环境拉起来。"""
    p, names = prof.path, prof.top_names
    hit, score = [], 0
    pkg = read_json(p / "package.json") if "package.json" in names else None
    scripts = (pkg or {}).get("scripts") or {}

    def usable(k):
        v = scripts.get(k)
        return isinstance(v, str) and v.strip() and not PLACEHOLDER_RE.search(v)

    for k in ("dev", "start", "serve", "up", "watch"):
        if usable(k):
            hit.append("npm run " + k)
            score += 50
            break

    for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        if (p / name).is_file():
            hit.append(name)
            score += 50
            break

    if names & {"justfile", "Justfile"}:
        hit.append("justfile")
        score += 45
    elif names & {"Taskfile.yml", "Taskfile.yaml"}:
        hit.append("Taskfile")
        score += 40

    mk = find_first(p, ("Makefile", "makefile", "GNUmakefile"))
    if mk:
        targets = parse_make_targets(read_text(mk))
        for t in ("dev", "run", "up", "start", "serve"):
            if t in targets:
                hit.append("make " + t)
                score += 45
                break

    for d in ("scripts", "bin", "dev", "tools"):
        sub = p / d
        if sub.is_dir():
            try:
                cand = [f.name for f in sub.iterdir()
                        if f.suffix.lower() in (".sh", ".bash", ".ps1", ".py", ".mjs", ".js", ".bat")]
            except OSError:
                cand = []
            boot = [s for s in cand if re.search(r"(dev|start|up|serve|run|boot)", s, re.I)]
            if boot:
                hit.append(f"{d}/{boot[0]}")
                score += 35
                break

    readme = find_first(p, ("README.md", "readme.md", "Readme.md", "README.rst", "README"))
    if readme:
        body = read_text(readme, 60_000)
        if re.search(r"(npm run|pnpm |yarn |make |docker[- ]compose|docker compose|"
                     r"uvicorn|poetry run|pipenv run|go run|cargo run|flutter run|"
                     r"dotnet run|swift run|python -m |\./gradlew|deno task)",
                     body, re.IGNORECASE):
            score += 15
            hit.append("README 有启动指令")

    if find_first(p, (".env.example", ".env.sample", ".env.template", ".env.dist")):
        score += 15
        hit.append(".env.example")

    lockers = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb",
               "poetry.lock", "uv.lock", "Pipfile.lock", "requirements.txt",
               "pyproject.toml", "go.sum", "Cargo.lock", "composer.lock",
               "Gemfile.lock", "pubspec.lock", "packages.lock.json")
    if find_first(p, lockers) and score < 80:
        score += 15
        hit.append("有依赖清单")

    # 语言默认入口：agent 靠常识就能想到，不构成瓶颈，但也不是完全摸黑
    if score == 0:
        for marker, cmd in (("go.mod", "go run ."), ("Cargo.toml", "cargo run"),
                            ("pubspec.yaml", "flutter run"), ("deno.json", "deno task dev"),
                            ("mix.exs", "mix phx.server"), ("Gemfile", "bundle exec rails s")):
            if marker in names:
                score += 25
                hit.append(cmd + "（语言默认）")
                break

    return min(score, 100), hit


def check_verify(prof: Profile):
    """改完三十秒内能不能知道对不对。"""
    p, names = prof.path, prof.top_names
    hit, score = [], 0
    pkg = read_json(p / "package.json") if "package.json" in names else None
    scripts = (pkg or {}).get("scripts") or {}

    def usable(k):
        v = scripts.get(k)
        return isinstance(v, str) and v.strip() and not PLACEHOLDER_RE.search(v)

    if usable("test") or usable("test:unit") or usable("test:ci"):
        hit.append("npm run test")
        score += 45
    if usable("lint"):
        hit.append("lint")
        score += 15
    if usable("typecheck") or usable("type-check") or usable("tsc"):
        hit.append("typecheck")
        score += 10
    elif usable("check") and re.search(r"^(?:npx\s+)?tsc\b[^;&|]*\s--noEmit(?:\s|$)", scripts["check"]):
        hit.append("npm run check（tsc --noEmit）")
        score += 10

    build_gate = {}
    if "npm run test" in hit:
        entry = "scripts/build.sh"
        calls = set(re.findall(r"^[ \t]*npm[ \t]+(?:run[ \t]+)?([\w:-]+)(?=[ \t]|$)",
                               read_text(p / entry), re.MULTILINE))
        if "build" in calls:
            build_gate = {"path": entry, "calls_test": any(
                k in calls and usable(k) for k in ("test", "test:unit", "test:ci")
            )}

    mk = find_first(p, ("Makefile", "makefile", "GNUmakefile"))
    if mk:
        targets = parse_make_targets(read_text(mk))
        if "test" in targets and "npm run test" not in hit:
            hit.append("make test")
            score += 40
        elif "check" in targets and "npm run test" not in hit:
            hit.append("make check")
            score += 35
        if "lint" in targets:
            score += 10

    cfg = (read_text(p / "pyproject.toml") + read_text(p / "pytest.ini")
           + read_text(p / "setup.cfg") + read_text(p / "tox.ini")).lower()
    if "pytest" in cfg and "npm run test" not in hit and "make test" not in hit:
        hit.append("pytest")
        score += 40
    if names & {"Cargo.toml"}:
        hit.append("cargo test")
        score += 20
    if names & {"go.mod"}:
        hit.append("go test")
        score += 20
    if names & {"pubspec.yaml"}:
        hit.append("flutter test")
        score += 20

    if (p / ".github" / "workflows").is_dir():
        hit.append("CI")
        score += 15
    for ci in (".gitlab-ci.yml", "Jenkinsfile", ".circleci", "azure-pipelines.yml", "bitbucket-pipelines.yml"):
        if (p / ci).exists():
            hit.append(ci.split("/")[0])
            score += 15
            break

    tests = prof.count_matching(TEST_GLOBS, cap=3)
    if tests:
        hit.append(f"{tests}+ 测试文件")
        score += 25 if tests >= 3 else 20

    return min(score, 100), hit, build_gate


def _read_agent_doc(p: Path):
    f = find_first(p, AGENT_FILES)
    if f is not None:
        return f, read_text(f)

    for d in AGENT_DIRS:
        sub = p / d
        if sub.is_dir():
            parts = []
            try:
                entries = [x for x in sub.rglob("*") if x.is_file() and x.suffix in (".md", ".mdc", ".txt")]
            except OSError:
                entries = []
            if entries:
                for x in entries[:20]:
                    parts.append(read_text(x, 60_000))
                return sub, "\n".join(parts)
    return None, ""


_SRC_SUFFIX_RE = re.compile(
    r"\.(ts|tsx|js|jsx|mjs|cjs|vue|py|go|rs|sql|json|ya?ml|toml|md|sh|css|scss)$")


def _looks_like_path(s: str) -> bool:
    """反引号里的东西是不是文件路径。

    排除掉的都是实测误报来源：网页路由（`/recharge/*`、`/api/:id`）、
    URL、命令行、通配和占位符。这些不是文件，拿去查存在性只会制造假红旗。
    """
    if not s or " " in s or s.startswith("~"):
        return False
    if re.search(r"[*?{}<>:$|=]", s) or "://" in s:
        return False
    if s.startswith(("/", "-", "@", "#", "…", "...", "npm", "pnpm", "make", "git")):
        return False
    if "/" in s:
        return True
    return bool(_SRC_SUFFIX_RE.search(s))


def _path_health(text: str, prof: "Profile"):
    """文档里引用的路径，现在还有多少真实存在。

    这是比 mtime 更硬的新鲜度证据：mtime 会被 clone 重置，引用失效不会。
    只写文件名（`App.tsx`）的引用，在仓库任意位置找到同名文件就算有效。
    """
    root = prof.path
    refs = [raw.strip().rstrip(".,;，。；") for raw in PATH_IN_BACKTICK_RE.findall(text)]
    refs = [s for s in refs if _looks_like_path(s)]
    if not refs:
        return 0, 0.0, []

    basenames = {r.rsplit("/", 1)[-1] for r in prof.rels}
    rels = set(prof.rels)
    uniq = list(dict.fromkeys(refs))[:40]
    alive, dead = 0, []
    for r in uniq:
        rr = r
        while rr.startswith("./"):
            rr = rr[2:]
        rr = rr.rstrip("/")
        ok = False
        if "/" not in rr:
            ok = rr in basenames or (root / rr).exists()
        else:
            ok = rr in rels or (root / rr).exists() or any(x.endswith("/" + rr) for x in rels)
        if ok:
            alive += 1
        else:
            dead.append(r)
    return len(uniq), alive / len(uniq), dead


def check_context(prof: Profile):
    """常驻上下文：是帮 agent 少走弯路，还是每轮都在收税。

    三个硬指标：信号密度（真知识占比）、路径有效性（文档是否还在说真话）、
    上下文税（长度 / 代码块 / 清单条数 / 说教表述）。
    """
    f, text = _read_agent_doc(prof.path)
    if f is None:
        return 0, ["缺 AGENTS.md"], {
            "lines": 0, "signal_ratio": 0.0, "file": "", "refs": 0,
            "valid_ratio": 0.0, "dead_refs": [], "fences": 0, "bullets": 0,
            "lecture": 0, "drift": "",
        }

    lines = [ln for ln in text.splitlines() if ln.strip()]
    n = len(lines)
    signal = sum(1 for ln in lines if SIGNAL_RE.search(ln))
    lecture = sum(1 for ln in lines
                  if LECTURE_RE.search(ln) and not SIGNAL_RE.search(ln))
    boiler = sum(1 for ln in lines if BOILERPLATE_RE.search(ln))
    fences = text.count("```") // 2
    bullets = len(re.findall(r"^\s*(?:[-*+]|\d+\.)\s+", text, re.MULTILINE))
    n_refs, valid_ratio, dead_refs = _path_health(text, prof)
    ratio = (signal / n) if n else 0.0

    score, hit = 25, [f.name, f"{n} 行"]
    drift = _instruction_drift(prof.path)
    if drift:
        hit.append(f"⚠ {drift}")
    if dead_refs:
        hit.append("⚠ 失效路径：" + "、".join(f"`{x}`" for x in dead_refs[:3]))

    # 长度：150 行内不收费，150-300 半价，超过 300 开始反向
    if n <= 150:
        score += 15
        hit.append("长度在预算内")
    elif n <= 300:
        score += 8
        hit.append(f"{n} 行，偏长")
    else:
        hit.append(f"⚠ {n} 行，相当于每轮加税")

    # 信号密度：真知识占比
    if ratio >= 0.25:
        score += 30
        hit.append(f"信号密度 {ratio:.0%}")
    elif ratio >= 0.10:
        score += 15
        hit.append(f"信号密度偏低 {ratio:.0%}")
    else:
        hit.append(f"⚠ 信号密度仅 {ratio:.0%}，基本是模板")

    # 路径有效性：文档是否还在说真话
    if n_refs >= 3:
        if valid_ratio >= 0.8:
            score += 30
            hit.append(f"{n_refs} 处路径全部有效")
        elif valid_ratio >= 0.5:
            score += 18
            hit.append(f"{n_refs} 处路径，{valid_ratio:.0%} 仍存在")
        else:
            score += 5
            hit.append(f"⚠ {n_refs} 处路径，仅 {valid_ratio:.0%} 存在")

    # 上下文税：这四项是「写得越多反而越差」的部分
    if lecture >= 5:
        score -= 12
        hit.append(f"⚠ {lecture} 条说教式表述，模型本来就懂")
    if fences >= 3:
        score -= 10
        hit.append(f"⚠ {fences} 个代码块，应该改成指路径")
    if bullets > 30:
        score -= 10
        hit.append(f"⚠ {bullets} 条清单，超量后会被忽略")
    if boiler >= 3:
        score -= 8
        hit.append("⚠ 套话偏多")

    if drift:
        score -= 10

    return max(0, min(score, 100)), hit, {
        "lines": n, "signal_ratio": ratio, "file": str(f),
        "refs": n_refs, "valid_ratio": valid_ratio, "dead_refs": dead_refs,
        "fences": fences, "bullets": bullets, "lecture": lecture,
        "drift": drift,
    }


def _instruction_drift(p: Path) -> str:
    """AGENTS.md 和 CLAUDE.md 同时存在、内容又各写各的，就是两份真相。

    Claude Code 只读 CLAUDE.md，Codex / Cursor 读 AGENTS.md。两份各自演进，
    换个工具 agent 就拿到另一套规则。合规写法：一份是正本，另一份是软链，
    或只有一行 `@AGENTS.md` 引用。
    """
    a, c = p / "AGENTS.md", p / "CLAUDE.md"
    if not (a.is_file() and c.is_file()):
        return ""
    try:
        if a.resolve() == c.resolve():
            return ""
    except OSError:
        return ""
    ta, tc = read_text(a).strip(), read_text(c).strip()
    if ta == tc:
        return ""
    if re.search(r"@AGENTS\.md|AGENTS\.md", tc) and len(tc.splitlines()) <= 15:
        return ""
    if re.search(r"@CLAUDE\.md|CLAUDE\.md", ta) and len(ta.splitlines()) <= 15:
        return ""
    return "AGENTS.md 与 CLAUDE.md 内容不一致（两份真相）"


def check_docs(prof: Profile):
    """有没有「查什么去哪」的索引。"""
    p = prof.path
    hit, score = [], 0
    readme = find_first(p, ("README.md", "readme.md", "Readme.md", "README.rst"))
    if readme:
        body = read_text(readme, 200_000)
        if len(body) > 500:
            score += 25
            hit.append("README 有实质内容")
        else:
            score += 10
            hit.append("README 偏薄")

    doc_dir = None
    for d in ("docs", "doc", "documentation", "wiki"):
        if (p / d).is_dir():
            doc_dir = p / d
            break

    if doc_dir:
        mds = []
        try:
            mds = [x for x in doc_dir.rglob("*.md")][:400]
        except OSError:
            pass
        if mds:
            score += 30
            hit.append(f"docs/ {len(mds)} 篇")
        if any(re.search(r"(arch|design|schema|data-model|structure|架构|设计)", x.name, re.I)
               for x in mds):
            score += 25
            hit.append("有架构/数据模型文档")
    elif prof.md_count >= 3:
        # 内容仓库 / 笔记库：md 直接摊在根目录，没有 docs/ 子目录
        score += 25
        hit.append(f"根目录 {prof.md_count} 篇 md")

    idx = False
    for name in ("README.md", "docs/README.md", "docs/index.md", "docs/SUMMARY.md",
                 "index.md", "SUMMARY.md", "mkdocs.yml", "docs/mkdocs.yml", "docs/conf.py"):
        f = p / name
        if f.is_file() and re.search(r"\[[^\]]+\]\([^)]+\)", read_text(f, 100_000)):
            idx = True
            break
    if idx:
        score += 20
        hit.append("有文档索引")

    return min(score, 100), hit


def check_ops(prof: Profile):
    """有没有统一入口，把 N 步压成 1 步。"""
    p, names = prof.path, prof.top_names
    hit, score = [], 0

    if names & {"Makefile", "makefile", "GNUmakefile", "justfile", "Justfile",
                "Taskfile.yml", "Taskfile.yaml"}:
        score += 40
        hit.append("Makefile/just/task")

    pkg = read_json(p / "package.json") if "package.json" in names else None
    if pkg and pkg.get("bin"):
        score += 30
        hit.append("bin 入口")

    for f, name in ((p / "pyproject.toml", "pyproject"), (p / "setup.py", "setup.py")):
        if f.is_file() and "[project.scripts]" in read_text(f).lower():
            score += 30
            hit.append("console_scripts")
            break

    if (p / "scripts").is_dir():
        score += 20
        hit.append("scripts/")

    usable = [k for k, v in ((pkg or {}).get("scripts") or {}).items()
              if isinstance(v, str) and v.strip() and not PLACEHOLDER_RE.search(v)]
    if len(usable) >= 4:
        score += 25
        hit.append(f"{len(usable)} 个 scripts")
    elif len(usable) >= 2:
        score += 12
        hit.append(f"{len(usable)} 个 scripts")

    blob = "".join(read_text(p / n) for n in
                   ("Makefile", "makefile", "justfile", "Taskfile.yml", "pyproject.toml"))
    blob += " ".join(str(v) for v in ((pkg or {}).get("scripts") or {}).values())
    if re.search(r"\b(db|psql|mysql|migrate|seed|schema|sqlite)\b", blob, re.IGNORECASE):
        score += 30
        hit.append("有 db 相关命令")

    # 项目级 skill / 斜杠命令：把「怎么做某类事」固化成 agent 可直接调用的流程
    ag = agent_harness(p)
    if ag["skills"]:
        score += 15
        hit.append(f"项目 skills {ag['skills']} 个")
    if ag["commands"]:
        score += 10
        hit.append(f"斜杠命令 {ag['commands']} 个")

    if score == 0:
        hit.append("缺统一入口")
    return min(score, 100), hit


DB_ENV_RE = re.compile(
    r"(DATABASE_URL|DB_URL|DB_HOST|DB_NAME|DB_USER|POSTGRES|MYSQL|MONGO|"
    r"SUPABASE|PLANETSCALE|NEON_|REDIS_URL)", re.IGNORECASE)

DB_DRIVER_RE = re.compile(
    r"\b(prisma|drizzle|knex|typeorm|sequelize|sqlalchemy|psycopg2?|asyncpg|"
    r"pymysql|mysql2|mongoose|gorm|diesel|sqlx|django\.db|alembic)\b", re.IGNORECASE)

# 「查数据该走哪」的入口：Makefile target / npm script / CLI 子命令
DB_CHANNEL_RE = re.compile(
    r"\b(db|sql|query|psql|mysql|sqlite|schema|migrate|seed|dump)\b", re.IGNORECASE)

READONLY_RE = re.compile(r"(read[\s_-]?only|只读|仅查询|select\s+only)", re.IGNORECASE)


def check_data_access(prof: Profile):
    """查正式数据走的是不是受控通道。

    这条比「有没有 .env.example」重要得多：有库没通道，agent 就只能自己
    拼连接串直连生产，一次 UPDATE 就是事故。
    """
    p = prof.path
    hit = []

    env_txt = ""
    env_files = prof.files_named((".env.example", ".env.sample", ".env.template", ".env.dist"))
    for f in env_files:
        env_txt += read_text(f, 50_000)

    # 有没有数据库：只看「连得上」的证据。migrations 目录不算——
    # 有 migration 说明管着库，不代表项目里有连接凭据。
    has_db = bool(DB_ENV_RE.search(env_txt))
    if not has_db:
        if prof.files_named(("schema.prisma", "alembic.ini")):
            has_db = True
        elif DB_DRIVER_RE.search(env_txt):
            has_db = True
        else:
            package_blobs = []
            for f in prof.files_named(("package.json",)):
                pkg0 = read_json(f) or {}
                deps = {}
                for k in ("dependencies", "devDependencies"):
                    if isinstance(pkg0.get(k), dict):
                        deps.update(pkg0[k])
                package_blobs.append(" ".join(deps.keys()))
            python_blobs = [read_text(f, 100_000) for f in
                            prof.files_named(("pyproject.toml", "requirements.txt", "setup.py"))]
            has_db = bool(DB_DRIVER_RE.search(" ".join(package_blobs + python_blobs)))

    # 受控通道：只认「真的能跑的命令」。文档里出现 migrate 这个词不算。
    blob = ""
    for f in prof.files_named(("Makefile", "makefile", "GNUmakefile", "justfile",
                               "Taskfile.yml", "Taskfile.yaml", "pyproject.toml")):
        blob += read_text(f, 200_000) + " "
    for f in prof.files_named(("package.json",)):
        pkg = read_json(f) or {}
        blob += " ".join(str(v) for v in ((pkg.get("scripts") or {}).values())) + " "
    # 脚本目录里的文件名也是证据，但不要把 prisma/schema.prisma 这类
    # 数据定义文件误当成查询入口。分隔符要允许 live_query.py 这类写法。
    script_rels = [rel for rel in prof.rels
                   if re.search(r"(^|/)(scripts|bin|tools)/", rel)]
    blob += " " + " ".join(script_rels)
    has_channel = bool(re.search(
        r"(?:^|[\s_./-])(db|sql|query|psql|mysql|sqlite|schema|migrate|seed)(?:$|[\s_./-])",
        blob, re.IGNORECASE))

    _af, agent_txt = _read_agent_doc(p)
    if not has_channel and agent_txt:
        # 文档里明确指了一条查询路径，也算（但它必须是句指引，不是巧合出现的词）
        has_channel = bool(re.search(
            r"(查(数据|库)|查询数据|db\s+query|query\.sh|psql |只读账号|只读库)",
            agent_txt, re.IGNORECASE))

    has_readonly = bool(READONLY_RE.search(blob) or READONLY_RE.search(env_txt)
                        or READONLY_RE.search(agent_txt))

    if not has_db:
        return 100, ["不涉及数据库"], {
            "has_db": False, "has_channel": False, "has_readonly": False}

    if has_channel and has_readonly:
        hit += ["有查询入口", "限定只读"]
        score = 100
    elif has_channel:
        hit += ["有查询入口", "⚠ 没写只读约束"]
        score = 65
    else:
        hit += ["⚠ 有库但没有查询入口"]
        score = 20
        if has_readonly:
            score = 35

    return score, hit, {
        "has_db": True, "has_channel": has_channel, "has_readonly": has_readonly}


def check_guard(prof: Profile):
    """出错时回不回得来。"""
    p = prof.path
    hit, score = [], 0

    if prof.files_named((".env.example", ".env.sample", ".env.template", ".env.dist")):
        score += 20
        hit.append(".env.example")

    gi = read_text(p / ".gitignore", 200_000)
    if re.search(r"^\s*[./]*\.env", gi, re.MULTILINE) or re.search(r"^\*\.env", gi, re.MULTILINE):
        score += 20
        hit.append(".gitignore 挡住 .env")

    mig_dirs = ("migrations", "migrate", "db/migrate", "alembic", "prisma/migrations",
                "src/migrations", "database/migrations", "supabase/migrations")
    has_migration = any(any(re.search(rf"(^|/){re.escape(d.strip('/'))}(/|$)", rel)
                            for rel in prof.rels) for d in mig_dirs)
    if has_migration:
        score += 20
        hit.append("有 migration")

    has_ci_or_hooks = any(re.search(r"(^|/)\.github/workflows/", rel) for rel in prof.rels)
    has_ci_or_hooks = has_ci_or_hooks or any(
        Path(rel).name in (".pre-commit-config.yaml", ".gitlab-ci.yml", "Jenkinsfile",
                           "azure-pipelines.yml", "bitbucket-pipelines.yml")
        or re.search(r"(^|/)\.husky(/|$)", rel)
        for rel in prof.rels
    )
    if has_ci_or_hooks:
        score += 15
        hit.append("CI/hooks")

    data_score, data_hit, data_meta = check_data_access(prof)
    score += round(data_score * 0.25)
    hit += data_hit

    # agent 护栏：写在配置里、由工具强制执行的规则。
    # 文档里写「不要跑 rm -rf」是约定，hook / deny 规则才是真拦得住。
    ag = agent_harness(p)
    if ag["hooks"]:
        score += 10
        hit.append("agent hooks：" + "/".join(ag["hooks"][:3]))
    if ag["deny"]:
        score += 10
        hit.append(f"agent 拒绝规则 {ag['deny']} 条")

    if score == 0:
        hit.append("缺护栏")
    return min(score, 100), hit, data_meta


def agent_harness(p: Path):
    """项目里给 agent 配的硬件：hooks、权限、项目级 skills / commands、MCP。"""
    out = {
        "hooks": [], "deny": 0, "allow": 0, "skills": 0, "commands": 0,
        "rules": 0, "mcp": False, "skill_locations": [], "rule_locations": [],
    }
    for f in (p / ".claude" / "settings.json", p / ".claude" / "settings.local.json"):
        cfg = read_json(f) or {}
        hooks = cfg.get("hooks") if isinstance(cfg.get("hooks"), dict) else {}
        for ev, items in hooks.items():
            if items and ev not in out["hooks"]:
                out["hooks"].append(ev)
        perm = cfg.get("permissions") if isinstance(cfg.get("permissions"), dict) else {}
        out["deny"] += len(perm.get("deny") or [])
        out["allow"] += len(perm.get("allow") or [])
    if (p / ".codex" / "hooks.json").is_file() or (p / ".cursor" / "hooks.json").is_file():
        out["hooks"].append("codex/cursor hooks")
    skill_dirs = (".agents/skills", ".dsh/skills", ".claude/skills",
                  ".codex/skills", ".cursor/skills")
    seen_skill_files = set()
    for d in skill_dirs:
        sd = p / d
        if sd.is_dir():
            try:
                count = 0
                found_here = False
                for x in sd.iterdir():
                    skill_file = x / "SKILL.md"
                    if not skill_file.is_file():
                        continue
                    found_here = True
                    target = os.path.realpath(skill_file)
                    if target not in seen_skill_files:
                        seen_skill_files.add(target)
                        count += 1
                out["skills"] += count
                if found_here:
                    out["skill_locations"].append(d)
            except OSError:
                pass
    for d in (".claude/commands", ".codex/prompts", ".cursor/commands"):
        sd = p / d
        if sd.is_dir():
            try:
                out["commands"] += sum(1 for x in sd.rglob("*.md"))
            except OSError:
                pass
    rule_dirs = (".agents/rules", ".cursor/rules", ".windsurf/rules",
                 ".amazonq/rules", ".continue/rules", ".github/instructions")
    for d in rule_dirs:
        sd = p / d
        if sd.is_dir():
            try:
                count = sum(1 for x in sd.rglob("*")
                            if x.is_file() and x.suffix in (".md", ".mdc", ".txt"))
                out["rules"] += count
                if count:
                    out["rule_locations"].append(d)
            except OSError:
                pass
    out["mcp"] = (p / ".mcp.json").is_file() or (p / ".cursor" / "mcp.json").is_file()
    return out


DEPLOY_COMMAND = re.compile(
    r"^(?:kubectl\s+apply\b|helm\s+upgrade\b|"
    r"""(?:(?:bash|sh|python3?)\s+)?["']?(?:[^\s"']*/)?deploy(?:[-_][\w.-]+)?\.(?:sh|py)["']?(?:\s|$))"""
)
RELEASE_COMMANDS = {
    "post_deploy_smoke": re.compile(
        r"""^(?:curl\s+.+/(?:healthz?|readyz?)\b|npm\s+run\s+(?:post-deploy-smoke|smoke)\b|"""
        r"""(?:(?:bash|sh|python3?)\s+)?["']?(?:[^\s"']*/)?(?:post-deploy-)?smoke\.(?:sh|py)["']?(?:\s|$))"""
    ),
    "readiness": re.compile(r"^(?:kubectl\s+rollout\s+status\b|curl\s+.+/readyz?\b)"),
    "rollback": re.compile(
        r"^(?:kubectl\s+rollout\s+undo\b|helm\s+rollback\b|"
        r"""(?:(?:bash|sh|python3?)\s+)?["']?(?:[^\s"']*/)?rollback(?:[-_][\w.-]+)?\.(?:sh|py)["']?(?:\s|$))"""
    ),
    "summary": re.compile(r""">>?\s*["']?\$(?:GITHUB_STEP_SUMMARY|\{GITHUB_STEP_SUMMARY\})["']?(?:\s|$)"""),
}


def workflow_runs(text):
    """提取常见 workflow steps 中的行内和多行 shell 命令。"""
    groups = []
    steps_indent = list_indent = key_indent = run_indent = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if run_indent is not None and indent > run_indent:
            groups[-1].append(line)
            continue
        run_indent = None
        if re.fullmatch(r"steps:\s*(?:#.*)?", line):
            steps_indent = indent
            list_indent = key_indent = None
            groups.append([])
        elif steps_indent is not None:
            if indent < steps_indent or (indent == steps_indent and not line.startswith("- ")):
                steps_indent = None
                continue
            item = re.match(r"-\s+", line)
            if item is not None and (list_indent is None or indent == list_indent):
                list_indent = indent
                key_indent = indent + item.end()
                line = line[item.end():]
            elif indent != key_indent:
                continue
            run = re.fullmatch(r"run:\s*(.+)", line)
            if run:
                value = run[1]
                if re.match(r"[|>][+-]?(?:\s|$)", value):
                    run_indent = key_indent
                else:
                    groups[-1].append(value.strip("\"'"))
    return groups


def release_capabilities(prof: Profile):
    """记录 workflow 的静态执行证据。"""
    workflows = sorted(rel for rel in prof.rels
                       if re.search(r"(^|/)\.github/workflows/[^/]+\.(yml|yaml)$", rel))
    deployments = []
    signals = dict.fromkeys(RELEASE_COMMANDS, False)
    for rel in workflows:
        for commands in workflow_runs(read_text(prof.path / rel, 200_000)):
            deploy = next((i for i, cmd in enumerate(commands) if DEPLOY_COMMAND.search(cmd)), None)
            if deploy is None:
                continue
            deployments.append(rel)
            for key, pattern in RELEASE_COMMANDS.items():
                signals[key] |= any(pattern.search(cmd) for cmd in commands[deploy + 1:])
    return {
        "workflow": bool(workflows), "workflows": workflows,
        "deployment_detected": bool(deployments), "deployment_workflows": sorted(set(deployments)),
        **signals,
    }


def build_capabilities(prof: Profile, kind: str, scores, evidence, data_meta, build_gate):
    """把启发式证据压成稳定的能力摘要，供 agent 和后续工具消费。

    分数适合人排序，能力摘要适合机器决定下一步。这里不声称命令一定能成功，
    只记录扫描到的入口和它们的证据。
    """
    ag = agent_harness(prof.path)
    release = release_capabilities(prof)
    return {
        "project": {
            "kind": kind,
            "path": str(prof.path),
            "files": len(prof.rels),
            "truncated": prof.truncated,
        },
        "run": {
            "available": scores["run"] >= 40,
            "score": scores["run"],
            "evidence": evidence["run"][:8],
        },
        "verify": {
            "available": scores["verify"] >= 40,
            "score": scores["verify"],
            "evidence": evidence["verify"][:8],
            "build_gate": build_gate,
        },
        "data_read": {
            "database_detected": bool(data_meta.get("has_db")),
            "entrypoint_detected": bool(data_meta.get("has_channel")),
            "readonly_declared": bool(data_meta.get("has_readonly")),
        },
        "agent_harness": {
            "hooks": ag["hooks"],
            "deny_rules": ag["deny"],
            "allow_rules": ag["allow"],
            "skills": ag["skills"],
            "commands": ag["commands"],
            "rules": ag["rules"],
            "skill_locations": ag["skill_locations"],
            "rule_locations": ag["rule_locations"],
            "mcp": ag["mcp"],
        },
        "docs_index": any("有文档索引" in str(x) for x in evidence["docs"]),
        "migration": any("有 migration" in str(x) for x in evidence["guard"]),
        "ci": any("CI/hooks" in str(x) for x in evidence["guard"]),
        "release": release,
    }


def check_fresh(prof: Profile):
    """文档比代码旧多少。旧的文档比没有更糟。"""
    f, _text = _read_agent_doc(prof.path)
    if f is None:
        doc_dir = None
        for d in ("docs", "doc", "documentation"):
            if (prof.path / d).is_dir():
                doc_dir = prof.path / d
                break
        cands = []
        if doc_dir:
            try:
                cands = [x for x in doc_dir.rglob("*.md")][:300]
            except OSError:
                cands = []
        if not cands:
            readme = find_first(prof.path, ("README.md", "readme.md"))
            if readme is not None:
                return 45, ["只有 README，无知识文档"]
            return 0, ["无文档可比对"]
        f = max(cands, key=mtime)

    base = prof.newest_src or prof.newest_any
    if base == 0:
        return 60, ["无可比对的源码"]

    gap = (base - mtime(f)) / 86400
    if gap <= 30:
        return 100, [f"同步（落后 {gap:.0f} 天）"]
    if gap <= 90:
        return 70, [f"落后 {gap:.0f} 天"]
    if gap <= 180:
        return 40, [f"⚠ 落后 {gap:.0f} 天"]
    return 10, [f"⚠ 落后 {gap:.0f} 天，可能已在说谎"]


# ---------------------------------------------------------------- 汇总

def public_vite_env(path):
    if path.name not in (".env.development", ".env.production") or path.is_symlink() or not path.is_file():
        return False
    with path.open("r", encoding="utf-8-sig") as source:
        text = source.read(16_385)
    if len(text) > 16_384:
        return False
    entries = [line.strip() for line in text.splitlines()
               if line.strip() and not line.lstrip().startswith("#")]
    public_setting = re.compile(
        r"VITE_MOCK_MODE=(?:true|false|0|1)|"
        r"VITE_(?:[A-Z0-9]+_)*BASE_URL=(?:https?://[A-Za-z0-9.-]+(?::\d+)?(?:/[A-Za-z0-9._/-]*)?"
        r"|/(?!/)[A-Za-z0-9._/-]*)"
    )
    return bool(entries) and all(public_setting.fullmatch(line) for line in entries)


def check_env_git(prof: Profile):
    """区分 Git 已跟踪、待提交和已忽略的环境文件。"""
    candidates = []
    for path in prof.files_named((".env", ".env.local", ".env.production", ".env.development")):
        try:
            if public_vite_env(path):
                continue
        except (OSError, UnicodeError):
            pass
        candidates.append(path.relative_to(prof.path).as_posix())
    status = {"tracked": [], "unignored": [], "unknown": []}
    if not candidates:
        return status
    try:
        result = subprocess.run(
            ["git", "--literal-pathspecs", "-C", str(prof.path), "ls-files",
             "-t", "-z", "--cached", "--others", "--exclude-standard", "--", *candidates],
            capture_output=True, check=True, timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        status["unknown"] = sorted(candidates)
        return status
    for entry in set(result.stdout.split(b"\0")) - {b""}:
        key = "unignored" if entry.startswith(b"? ") else "tracked"
        status[key].append(os.fsdecode(entry[2:]))
    return {key: sorted(paths) for key, paths in status.items()}


def collect_risks(prof: Profile, ctx_meta, data_meta, scores, kind, env_git):
    """红旗：不是分数问题，是「现在就该停下来处理」的问题。

    分数用来排序，红旗用来叫停。混在一起会让人对 72 分麻木，
    却对「生产库没有只读保护」毫无反应。
    """
    risks = []

    if env_git["tracked"]:
        risks.append({
            "level": "high", "title": "Git 已跟踪可能含凭据的 .env",
            "files": env_git["tracked"],
            "why": "Git 索引包含 " + "、".join(env_git["tracked"]) + "。需核对是否含凭据和是否进入提交。",
        })
    if env_git["unignored"]:
        risks.append({
            "level": "high", "title": "可能含凭据的 .env 未被忽略",
            "files": env_git["unignored"],
            "why": "Git 未忽略 " + "、".join(env_git["unignored"]) + "，这些文件可能被意外提交。",
        })

    if data_meta.get("has_db") and not data_meta.get("has_channel"):
        risks.append({
            "level": "high",
            "title": "有数据库，但没有查询入口",
            "why": "agent 只能自己拼连接串直连生产，一次 UPDATE 就是事故",
        })

    if data_meta.get("has_db") and data_meta.get("has_channel") and not data_meta.get("has_readonly"):
        risks.append({
            "level": "med",
            "title": "查询入口没写只读约束",
            "why": "入口有了，但没有任何地方说明「只能读」，模型会认为写也是允许的",
        })

    if ctx_meta.get("refs", 0) >= 5 and ctx_meta.get("valid_ratio", 1.0) < 0.5:
        risks.append({
            "level": "med",
            "title": "AGENTS.md 引用的路径半数不存在",
            "why": "文档已经和代码脱节，会主动误导。失效示例："
                   + "、".join(ctx_meta.get("dead_refs", [])[:3]),
        })

    if ctx_meta.get("drift"):
        risks.append({
            "level": "med",
            "title": "AGENTS.md 与 CLAUDE.md 各写各的",
            "why": "换个工具 agent 就拿到另一套规则。留一份正本，另一份改成软链或一行 @AGENTS.md",
        })

    if ctx_meta.get("lines", 0) > 300:
        risks.append({
            "level": "med",
            "title": f"AGENTS.md {ctx_meta['lines']} 行",
            "why": "每轮都占上下文，挤掉真正有用的内容，理解力反而下降",
        })

    has_mig = any(re.search(r"(^|/)(migrations|migrate|alembic)(/|$)", rel)
                  or re.search(r"(^|/)prisma/migrations(/|$)", rel)
                  for rel in prof.rels)
    has_ci = any(re.search(r"(^|/)\.github/workflows/", rel) for rel in prof.rels)
    has_ci = has_ci or any(Path(rel).name in
                           (".gitlab-ci.yml", "Jenkinsfile", "azure-pipelines.yml",
                            "bitbucket-pipelines.yml") for rel in prof.rels)
    if has_mig and not has_ci:
        risks.append({
            "level": "low",
            "title": "有 migration 但没有 CI",
            "why": "改库没人拦，只能靠自觉",
        })

    return risks


def build_audit_quality(prof: Profile, cfg):
    """报告扫描器自身的可信度，避免把扫描缺口归因给项目。"""
    warnings = []
    if prof.truncated:
        warnings.append({
            "code": "scan_truncated",
            "title": "扫描达到文件上限",
            "detail": f"已扫描 {len(prof.rels)} 个文件，上限为 {cfg['max_files']}。",
            "next_action": "提高 max_files，或把生成目录加入 ignore_dirs 后重跑。",
        })
    if prof.errors:
        warnings.append({
            "code": "scan_access_errors",
            "title": "部分路径无法读取",
            "detail": f"扫描遇到 {prof.errors} 个读取错误。",
            "next_action": "确认目录权限后重跑，避免把未读到的内容当成缺失。",
        })
    return {
        "complete": not warnings,
        "files_scanned": len(prof.rels),
        "max_files": cfg["max_files"],
        "warnings": warnings,
    }


def build_findings(risks, quality, kind, scores, capabilities, env_git):
    """把发现按责任归属分组，供人和后续 agent 选择正确的修复对象。"""
    project = []
    for risk in risks:
        project.append({
            "owner": "project",
            "severity": risk["level"],
            "title": risk["title"],
            "evidence": risk["why"],
            "confidence": "high",
            "next_action": "在项目内补齐对应入口、规则或护栏。",
        })

    def add_gap(title, evidence, next_action):
        project.append({
            "owner": "project",
            "severity": "med",
            "title": title,
            "evidence": evidence,
            "confidence": "medium",
            "next_action": next_action,
        })

    if scores.get("verify", 0) < 60:
        add_gap("快速验证入口不足", f"verify 当前为 {scores['verify']}/100。",
                "补充单文件测试、快速检查或 smoke 入口，并在项目规则中写明用法。")
    if scores.get("ops", 0) < 60:
        add_gap("统一操作入口不足", f"ops 当前为 {scores['ops']}/100。",
                "把高频启动、测试、查询或排障流程收成稳定的项目命令。")

    harness = capabilities.get("agent_harness", {})
    data = capabilities.get("data_read", {})
    if data.get("database_detected") or capabilities.get("project", {}).get("files", 0) > 200:
        if not harness.get("hooks"):
            add_gap("项目缺少 agent hooks", "扫描未发现项目级 hooks。",
                    "增加只运行快速检查的项目 hooks，并保留完整检查入口。")
        if not harness.get("deny_rules"):
            add_gap("项目缺少 agent 拒绝规则", "扫描未发现工具层 deny rules。",
                    "在项目 agent 配置中拒绝读取敏感文件和执行高风险命令。")
        if scores.get("ops", 0) < 80 and not harness.get("skills"):
            add_gap("项目缺少高频流程 skill", "扫描未发现项目级 skills。",
                    "把发布、改库、外部接口或其他高频多步流程固化成项目 skill。")
        if not harness.get("rules"):
            add_gap("项目缺少跨工具常驻规则", "扫描未发现 .agents/rules 或其他工具的规则目录。",
                    "建立一份规则正本，再按工具需要提供适配入口。")

    skill = []
    for warning in quality["warnings"]:
        skill.append({
            "owner": "skill",
            "severity": "med",
            "title": warning["title"],
            "evidence": warning["detail"],
            "confidence": "high",
            "next_action": warning["next_action"],
        })

    interaction = []
    verification = []
    release = capabilities["release"]
    if release["deployment_detected"] and not release["post_deploy_smoke"]:
        verification.append({
            "owner": "both", "title": "复核发布后冒烟入口",
            "evidence": "发现部署命令，未在 workflow 同一任务中的后续步骤识别到冒烟。部署脚本可能已经包含验证。",
            "confidence": "medium",
            "next_action": "沿部署命令核对现有脚本。缺少验证时，在同一发布流程补上冒烟。",
        })
    if env_git["unknown"]:
        verification.append({
            "owner": "both", "title": "环境文件的 Git 状态需要复核",
            "evidence": "无法核对以下文件的 Git 状态：" + "、".join(env_git["unknown"]),
            "confidence": "high",
            "next_action": "在可读的 Git 检出中重扫，核对文件是否被跟踪或忽略。",
        })
    if kind == "unknown":
        interaction.append({
            "owner": "both",
            "severity": "med",
            "title": "项目类型未能确认",
            "evidence": "通用项目标记和语言兜底都没有给出明确类型。",
            "confidence": "high",
            "next_action": "补充项目 profile 或增加通用识别规则后重跑。",
        })
    if quality["warnings"]:
        verification.append({
            "owner": "both",
            "title": "当前分数和缺口需要在完整扫描后复核",
            "evidence": "扫描质量存在警告，启发式结果不应直接转成项目改动。",
            "confidence": "high",
            "next_action": "先消除扫描质量警告，再决定是否修改项目。",
        })

    return {
        "skill_findings": skill,
        "project_findings": project,
        "interaction_findings": interaction,
        "verification_needed": verification,
    }


def audit_one(p: Path, cfg):
    prof = Profile(p, cfg["max_files"], set(cfg["ignore_dirs"]))
    kind = detect_kind(prof)

    run_s, run_h = check_run(prof)
    ver_s, ver_h, build_gate = check_verify(prof)
    ctx_s, ctx_h, ctx_meta = check_context(prof)
    doc_s, doc_h = check_docs(prof)
    ops_s, ops_h = check_ops(prof)
    gd_s, gd_h, data_meta = check_guard(prof)
    fr_s, fr_h = check_fresh(prof)

    scores = {"run": run_s, "verify": ver_s, "context": ctx_s, "docs": doc_s,
              "ops": ops_s, "guard": gd_s, "fresh": fr_s}
    evidence = {"run": run_h, "verify": ver_h, "context": ctx_h, "docs": doc_h,
                "ops": ops_h, "guard": gd_h, "fresh": fr_h}
    # 展示时只留几条，带 ⚠ 的必须先露出来——那些才是要动手的
    for _k, _hits in evidence.items():
        evidence[_k] = sorted(_hits, key=lambda s: 0 if str(s).startswith("⚠") else 1)
    weights = cfg["weights"]
    na = set(DIM_NOT_APPLICABLE.get(kind, set()))
    eff = {k: w for k, w in weights.items() if k not in na}
    weighted = sum(scores[k] * eff[k] for k in eff) / max(sum(eff.values()), 1)

    gates, capped = [], False
    if kind not in set(cfg["gate_exempt_kinds"]):
        g = cfg["gate"]
        loose = kind.endswith("-script") or kind == "script-collection"
        thr_run = g["script_collection_run"] if loose else g["run"]
        thr_ver = g["script_collection_verify"] if loose else g["verify"]
        # 游戏引擎项目「运行」是打开编辑器，CLI 天然起不来，不拿这个卡它
        if kind == "game":
            thr_run = 0
        if scores["run"] < thr_run:
            gates.append("run")
        if scores["verify"] < thr_ver:
            gates.append("verify")
        capped = bool(gates)

    total = min(weighted, cfg["gate"]["cap"]) if capped else weighted

    band = ("成熟" if total >= 85 else "可用" if total >= 70 else
            "欠账" if total >= 50 else "裸奔" if total >= 30 else "不可用")
    if total < 30 and kind in ("content", "docs-only"):
        band = "待整理"
    if kind == "unknown":
        band = "非软件项目"

    weakest = sorted(eff.keys(), key=lambda k: scores[k])[:2]
    max_gain = max(eff[k] * (100 - scores[k]) / 100.0 for k in eff)

    env_git = check_env_git(prof)
    risks = collect_risks(prof, ctx_meta, data_meta, scores, kind, env_git)
    quality = build_audit_quality(prof, cfg)
    capabilities = build_capabilities(prof, kind, scores, evidence, data_meta, build_gate)
    findings = build_findings(risks, quality, kind, scores, capabilities, env_git)

    result = {
        "name": p.name,
        "path": str(p),
        "kind": kind,
        "score": round(total, 1),
        "band": band,
        "weighted": round(weighted, 1),
        "capped": capped,
        "gates": gates,
        "scores": scores,
        "evidence": evidence,
        "weakest": [(k, scores[k]) for k in weakest],
        "max_gain": round(max_gain, 1),
        "context_meta": ctx_meta,
        "data": data_meta,
        "risks": risks,
        "audit_quality": quality,
        "findings": findings,
        "files": len(prof.rels),
        "truncated": prof.truncated,
        "main_lang": prof.main_lang,
        "capabilities": capabilities,
        "env_git": env_git,
    }
    result["next_steps"] = build_steps(result)[:3]
    return result


# ---------------------------------------------------------------- 处方（--plan）

FIX_COMMIT_RE = re.compile(
    r"^(fix|hotfix|revert|bugfix)|修复|回滚|热修|紧急|线上|事故|误删|不要再", re.IGNORECASE)


def mine_git_lessons(p: Path, limit: int = 15):
    """从 git 历史挖 AGENTS.md 的原料：修复类提交，以及被反复改的文件。

    这些是「踩过的坑」最直接的证据。模板人人会写，这些只有这个仓库有。
    """
    if not (p / ".git").exists():
        return {"fixes": [], "hot_files": []}

    def git(*a):
        try:
            r = subprocess.run(["git", "-C", str(p), *a], capture_output=True,
                               text=True, encoding="utf-8", errors="ignore", timeout=20)
            return r.stdout if r.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    fixes = []
    for ln in git("log", "-n", "400", "--no-merges", "--format=%h\t%ad\t%s",
                  "--date=short").splitlines():
        parts = ln.split("\t", 2)
        if len(parts) == 3 and FIX_COMMIT_RE.search(parts[2]):
            fixes.append({"sha": parts[0], "date": parts[1], "subject": parts[2][:120]})
        if len(fixes) >= limit:
            break

    churn = Counter()
    for ln in git("log", "-n", "300", "--no-merges", "--name-only", "--format=").splitlines():
        ln = ln.strip()
        if ln and not re.search(r"(lock|\.lock|package-lock|pnpm-lock|yarn\.lock|\.md)$", ln):
            churn[ln] += 1
    hot = [{"file": f, "commits": c} for f, c in churn.most_common(8) if c >= 5]
    return {"fixes": fixes, "hot_files": hot}


def build_steps(r, active_repo=False):
    """将静态证据转成按优先级排列的补强动作。"""
    s, ctx, data = r["scores"], r["context_meta"], r["data"]
    caps = r["capabilities"]
    ag = caps["agent_harness"]
    env = r["env_git"]
    na = DIM_NOT_APPLICABLE.get(r["kind"], set())
    steps = []

    def add(dim, title, files, why, accept):
        steps.append({"dim": dim, "title": title, "files": files, "why": why,
                      "accept": accept})

    if env["tracked"]:
        add("guard", "核对 Git 已跟踪的环境文件", env["tracked"],
            "Git 索引已包含这些可能含凭据的文件",
            "确认文件用途。处理确含凭据的文件，轮换已经进入提交的凭据")
    if env["unignored"]:
        add("guard", "忽略本地环境文件", env["unignored"] + [".gitignore"],
            "Git 会将这些可能含凭据的文件列为可提交",
            "用 git check-ignore 核对对应路径已被忽略")
    if r["audit_quality"]["warnings"]:
        add("scan", "补齐扫描范围后复核", [],
            " ".join(w["detail"] for w in r["audit_quality"]["warnings"]),
            "调整扫描上限、忽略目录或读取权限后重跑，确认扫描完成")
        return steps
    if data.get("has_db") and not data.get("has_channel"):
        add("guard", "建只读查询入口", ["scripts/db-query.*", "Makefile: db-query", "AGENTS.md 一行"],
            "识别到数据库，未找到统一查询入口", "用测试数据执行一条查询，并确认入口拒绝写操作")
    if env["unknown"]:
        add("guard", "核对环境文件的 Git 状态", env["unknown"],
            "当前扫描无法确认文件是否被 Git 跟踪或忽略",
            "在可读的 Git 检出中重跑，确认文件状态")
    release = caps["release"]
    if release["deployment_detected"] and not release["post_deploy_smoke"]:
        add("verify", "复核发布后冒烟入口", release["deployment_workflows"],
            "发现部署命令，冒烟可能在部署脚本中",
            "核对现有脚本，在测试环境验证发布后的健康检查和关键业务路径")
    build_gate = caps["verify"]["build_gate"]
    if build_gate and not build_gate["calls_test"]:
        add("verify", "复核构建的测试门禁", [build_gate["path"], "package.json"],
            "项目已有 npm 测试，构建脚本未直接调用。确认流水线是否在构建前运行测试",
            "复用已有测试命令，验证测试失败能中止构建或阻止产物发布")
    if ctx.get("drift"):
        add("context", "合并 AGENTS.md / CLAUDE.md 为一份正本",
            ["AGENTS.md（正本）", "CLAUDE.md → 一行 @AGENTS.md"],
            "两份规则各自演进，换工具就换规则", "context 证据里不再出现「两份真相」")
    if ctx.get("dead_refs"):
        add("context", "修或删失效路径", ["AGENTS.md"],
            "失效示例：" + "、".join(ctx["dead_refs"][:5]), "context 证据里不再有「失效路径」")
    if ctx.get("lines", 0) > 150:
        add("context", f"AGENTS.md 从 {ctx['lines']} 行砍到 150 行内",
            ["AGENTS.md", "docs/（详细步骤移过去）"],
            "按「不说 agent 会不会做错」逐条过", "行数 ≤150 且 context ≥ 70")
    elif s["context"] < 40:
        add("context", "写 80 行以内的 AGENTS.md", ["AGENTS.md", "CLAUDE.md → @AGENTS.md"],
            "原料见下方 git 修复记录，不写技术栈介绍", "context ≥ 70")
    if s["verify"] < 60 and "verify" not in na:
        add("verify", "加单文件测试入口 + 一键 check", ["Makefile: test / test-one / check"],
            "改完 30 秒内知道对错", "verify ≥ 60，`make check` 一次通过")
    has_run_entry = any(not str(h).startswith("⚠") and h != "有依赖清单"
                        for h in r["evidence"]["run"])
    if s["run"] < 60 and not has_run_entry and "run" not in na:
        add("run", "加一条启动命令", ["Makefile: dev"],
            "agent 不用读 README 拼命令", "干净目录里 `make dev` 一次成功")

    # agent 硬护栏只对「出事有代价」的项目开：有库、有凭据、或改动频繁
    stakes = (data.get("has_db") or (Path(r["path"]) / ".env.example").is_file()
              or r["files"] > 200 or active_repo)
    if stakes and not ag["hooks"]:
        add("guard", "配 agent hooks", ["项目工具对应的 hooks 配置"],
            "改完自动跑快速检查；拦危险命令（rm -rf、git push -f、直连生产库）",
            "guard 证据出现「agent hooks」")
    if stakes and not ag["deny_rules"]:
        add("guard", "配 agent 拒绝规则", ["项目工具对应的权限配置"],
            "读 .env、强推、删库这类操作在工具层拒绝，不靠 agent 自觉", "guard 证据出现「拒绝规则」")
    if stakes and not ag["skills"] and s["ops"] < 80:
        add("ops", "把高频流程做成项目 skill", [".agents/skills/<name>/SKILL.md"],
            "发版、加接口、改表这类多步流程，每次都要重新解释", "ops 证据出现「项目 skills」")
    if s["docs"] < 60:
        add("docs", "补文档索引", ["docs/README.md"],
            "agent 不知道去哪查，只能全文 grep", "docs ≥ 70")

    return steps


def build_plan(r, p: Path):
    git = mine_git_lessons(p)
    steps = build_steps(r, active_repo=len(git["hot_files"]) >= 3)
    return {"mode": "plan", "name": r["name"], "path": r["path"], "score": r["score"],
            "band": r["band"], "steps": steps, "harness": agent_harness(p),
            "capabilities": r.get("capabilities", {}),
            "audit_quality": r.get("audit_quality", {}),
            "findings": r.get("findings", {}), "git": git}


def build_bootstrap_contract(plan):
    """生成通用基建合同草案，不写入目标项目。"""
    caps = plan.get("capabilities", {})
    missing = []
    for key in ("run", "verify"):
        if not caps.get(key, {}).get("available"):
            missing.append(key)
    data = caps.get("data_read", {})
    if data.get("database_detected") and not data.get("entrypoint_detected"):
        missing.append("data_read")
    harness = caps.get("agent_harness", {})
    if not harness.get("hooks"):
        missing.append("agent_hooks")
    if not harness.get("deny_rules"):
        missing.append("agent_deny_rules")
    if not harness.get("skills"):
        missing.append("project_skills")
    if not harness.get("rules"):
        missing.append("agent_rules")
    if not caps.get("docs_index"):
        missing.append("docs_index")
    release = caps.get("release", {})
    if release.get("deployment_detected") and not release.get("post_deploy_smoke"):
        missing.append("release_verify")

    return {
        "schema_version": 1,
        "project": {
            "name": plan["name"],
            "path": plan["path"],
            "kind": caps.get("project", {}).get("kind"),
        },
        "detected": caps,
        "missing_capabilities": missing,
        "candidate_files": sorted({f for step in plan["steps"] for f in step["files"]}),
        "write_policy": "plan_only",
    }


def render_plan(plan):
    title = "Agent 基建草案" if plan.get("mode") == "bootstrap" else "补强处方"
    L = [f"# {title} · {plan['name']}（当前 {plan['score']} 分 · {plan['band']}）", "",
         f"`{plan['path']}`", "",
         "> 这是草案，不会改任何文件。逐条确认后再动手，补完重跑一次体检对比分数。", ""]
    quality = plan.get("audit_quality", {})
    if quality.get("warnings"):
        L.append("## Skill 扫描质量")
        L.append("")
        for warning in quality["warnings"]:
            L.append(f"- **{warning['title']}**：{warning['detail']} {warning['next_action']}")
        L.append("")

    findings = plan.get("findings", {})
    for heading, key in (("Skill 问题", "skill_findings"),
                         ("项目问题", "project_findings"),
                         ("交互问题", "interaction_findings"),
                         ("需要复核", "verification_needed")):
        items = findings.get(key) or []
        if not items:
            continue
        L.append(f"## {heading}")
        L.append("")
        for item in items:
            L.append(f"- **{item['title']}**（负责人：{item['owner']}，置信度：{item['confidence']}）")
            L.append(f"  - 证据：{item['evidence']}")
            L.append(f"  - 下一步：{item['next_action']}")
        L.append("")

    if plan.get("bootstrap_contract"):
        contract = plan["bootstrap_contract"]
        L.append("## 基建合同草案")
        L.append("")
        L.append("- 缺少能力：" + ("、".join(contract["missing_capabilities"]) or "无"))
        L.append("- 候选文件：" + ("、".join(contract["candidate_files"]) or "无"))
        L.append("- 写入策略：只出草案")
        L.append("")
    L.append("## 动作清单（按顺序做）")
    L.append("")
    for i, st in enumerate(plan["steps"], 1):
        L.append(f"{i}. **{st['title']}**（{st['dim']}）")
        L.append(f"   - 文件：{'；'.join(st['files'])}")
        L.append(f"   - 为什么：{st['why']}")
        L.append(f"   - 验收：{st['accept']}")
    if not plan["steps"]:
        L.append("没有需要补的。别再刷分，去建失败样本集。")
    g = plan["git"]
    if g["fixes"]:
        L += ["", "## AGENTS.md 原料：最近的修复提交", "",
              "逐条问：这个坑写一句话进 AGENTS.md，下一个 agent 还会踩吗？会踩就写。", ""]
        L += [f"- `{x['sha']}` {x['date']} {x['subject']}" for x in g["fixes"]]
    if g["hot_files"]:
        L += ["", "## 改动最频繁的文件", "",
              "反复改的地方通常有隐式耦合或反直觉规则，值得在 AGENTS.md 里点名。", ""]
        L += [f"- `{x['file']}`（{x['commits']} 次）" for x in g["hot_files"]]
    L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------- 输出

def render_md(results, root, cfg):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    L = []
    L.append(f"# 项目基座体检 · {now}")
    L.append("")
    L.append(f"扫描：`{root}`　·　项目 {len(results)} 个　·　audit v{VERSION}")
    L.append("")
    L.append("> 分数测的不是「文件在不在」，是「agent 在这个项目里要跑几次冤枉路」。")
    L.append(f"> `run` 或 `verify` 低于阈值时总分被压到 {cfg['gate']['cap']} 以下——起不来、验不了，其余都是纸面。")
    L.append("")

    quality_rows = [(r["name"], w) for r in results
                    for w in r.get("audit_quality", {}).get("warnings", [])]
    if quality_rows:
        L.append("## Skill 扫描质量")
        L.append("")
        L.append("这些提示描述扫描器的覆盖范围，不能直接当作项目缺陷。")
        L.append("")
        for name, warning in quality_rows:
            L.append(f"- `{name}`：**{warning['title']}**。{warning['detail']} {warning['next_action']}")
        L.append("")

    grouped = (("项目问题", "project_findings"), ("交互问题", "interaction_findings"),
               ("需要复核", "verification_needed"))
    for heading, key in grouped:
        rows = [(r["name"], item) for r in results for item in r.get("findings", {}).get(key, [])]
        if not rows:
            continue
        L.append(f"## {heading}")
        L.append("")
        for name, item in rows:
            L.append(f"- `{name}`：**{item['title']}**（负责人：{item['owner']}，置信度：{item['confidence']}）。{item['next_action']}")
        L.append("")

    all_risks = [(r["name"], x) for r in results for x in r.get("risks", [])]
    if all_risks:
        lvl = {"high": 0, "med": 1, "low": 2}
        all_risks.sort(key=lambda t: lvl.get(t[1]["level"], 9))
        L.append("## 风险（先看这个）")
        L.append("")
        L.append("这几条不是分数问题，是现在就该停下来处理的。")
        L.append("")
        for name, rk in all_risks:
            tag = {"high": "**高**", "med": "中", "low": "低"}.get(rk["level"], "·")
            L.append(f"- {tag} · `{name}` — {rk['title']}。{rk['why']}")
        L.append("")

    L.append("## 下一步")
    L.append("")
    if not any(r["next_steps"] for r in results):
        L.append("当前证据未显示需要优先补强的事项。")
        L.append("")
    for r in results:
        if not r["next_steps"]:
            continue
        L.extend([f"### {r['name']}", ""])
        for i, step in enumerate(r["next_steps"], 1):
            L.append(f"{i}. **{step['title']}**。{step['why']}")
            if step["files"]:
                L.append("   - 相关文件 " + "、".join(f"`{f}`" for f in step["files"]))
            L.append(f"   - 验收 {step['accept']}")
        L.append("")

    L.append("## 总览")
    L.append("")
    L.append("| 项目 | 类型 | 主语言 | 分数/100 | 档位 | 卡点 | 最短板 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in results:
        gate = "⚠ " + "/".join(GATE_LABELS[g] for g in r["gates"]) if r["gates"] else "—"
        weak = "、".join(f"{k} {v}" for k, v in r["weakest"])
        flag = " *" if r["truncated"] else ""
        L.append(f"| {r['name']}{flag} | {r['kind']} | {r['main_lang'] or '—'} | "
                 f"**{r['score']}** | {r['band']} | {gate} | {weak} |")
    if any(r["truncated"] for r in results):
        L.append("")
        L.append("`*` = 文件数超过扫描上限，结果可能不完整（用 `max_files` 调大）。")
    L.append("")

    L.append("## 逐项目明细")
    for r in results:
        L.append("")
        L.append(f"### {r['name']}　`{r['score']}` · {r['band']} · {r['kind']}")
        L.append("")
        L.append(f"`{r['path']}`")
        L.append("")
        L.append("| 维度 | 得分 | 权重 | 证据 |")
        L.append("|---|---|---|---|")
        for k in ("run", "verify", "context", "docs", "ops", "guard", "fresh"):
            ev = "；".join(r["evidence"][k][:4]) or "—"
            L.append(f"| {DIM_LABELS[k]} | {r['scores'][k]} | {cfg['weights'][k]}% | {ev} |")
        if r["capped"]:
            L.append("")
            cap = cfg["gate"]["cap"]
            why = "、".join(GATE_LABELS[g] for g in r["gates"])
            if r["weighted"] >= cap:
                L.append(f"**总分被压制**：加权 {r['weighted']}，因 {why} 压到 {cap} 以下。")
            else:
                L.append(f"**触发封顶**：因 {why}，上限 {cap}；当前加权 {r['weighted']}。")
    L.append("")
    return "\n".join(L)


def render_csv(results):
    cols = ["name", "kind", "main_lang", "score", "band", "run", "verify",
            "context", "docs", "ops", "guard", "fresh", "path"]
    L = [",".join(cols)]
    for r in results:
        row = [r["name"], r["kind"], r["main_lang"], str(r["score"]), r["band"]]
        row += [str(r["scores"][k]) for k in ("run", "verify", "context", "docs", "ops", "guard", "fresh")]
        row.append(r["path"])
        L.append(",".join('"' + str(x).replace('"', '""') + '"' for x in row))
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(
        description="项目基座体检：测 agent 在这个项目里要跑几次冤枉路")
    ap.add_argument("--root", default=".", help="扫描根目录")
    ap.add_argument("--depth", type=int, default=0, help="递归深度（默认取配置里的 3）")
    ap.add_argument("--include-nested", action="store_true",
                    help="root 本身是项目时继续扫描其内部项目（默认只扫描 root）")
    ap.add_argument("--only", default="", help="只看这些项目名，逗号分隔")
    ap.add_argument("--exclude", default="", help="排除这些项目名，逗号分隔")
    ap.add_argument("--top", type=int, default=0, help="只输出最差的 N 个")
    ap.add_argument("--format", default="md", choices=["md", "json", "csv", "html"],
                    help="输出格式；html 会生成自包含报告文件")
    ap.add_argument("--json", default="", help="额外落一份 JSON")
    ap.add_argument("--out", default="", help="结果写入文件（默认 stdout）")
    ap.add_argument("--open", action="store_true", help="html 生成后用浏览器打开")
    ap.add_argument("--config", default="", help="配置文件（JSON），覆盖权重/阈值/忽略目录")
    ap.add_argument("--plan", action="store_true",
                    help="对 --root 指向的单个项目输出补强处方（含 git 修复记录），不改文件")
    ap.add_argument("--bootstrap", action="store_true",
                    help="生成通用 Agent 基建合同和补强草案，不改文件")
    ap.add_argument("--version", action="version", version=f"audit {VERSION}")
    args = ap.parse_args()

    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if args.config:
        try:
            cfg = merge_config(cfg, json.loads(read_text(Path(args.config))))
        except Exception as e:
            print(f"配置读取失败，用默认值：{e}", file=sys.stderr)
    if args.depth:
        cfg["depth"] = args.depth

    root = Path(args.root).expanduser().resolve()
    if not root.exists():
        print(f"路径不存在: {root}", file=sys.stderr)
        return 2

    if args.plan or args.bootstrap:
        plan = build_plan(audit_one(root, cfg), root)
        if args.bootstrap:
            plan["mode"] = "bootstrap"
            plan["bootstrap_contract"] = build_bootstrap_contract(plan)
        body = (json.dumps(plan, ensure_ascii=False, indent=2) if args.format == "json"
                else render_plan(plan))
        if args.out:
            Path(args.out).expanduser().write_text(body, encoding="utf-8")
            print(f"已写入 {args.out}")
        else:
            print(body)
        return 0

    projects = discover(root, cfg["depth"], set(cfg["ignore_dirs"]), args.include_nested)
    if args.only:
        want = {s.strip().lower() for s in args.only.split(",") if s.strip()}
        projects = [p for p in projects if p.name.lower() in want]
    if args.exclude:
        bad = {s.strip().lower() for s in args.exclude.split(",") if s.strip()}
        projects = [p for p in projects if p.name.lower() not in bad]
    if not projects:
        print("没找到项目。试试 --depth 加大，或确认根目录选对了。", file=sys.stderr)
        return 1

    results = []
    for p in projects:
        try:
            results.append(audit_one(p, cfg))
        except Exception as e:
            print(f"[skip] {p.name}: {type(e).__name__}: {e}", file=sys.stderr)

    # 认不出类型的目录排在最后：它们多半不是软件项目，不该占着报告头部
    results.sort(key=lambda r: (r["kind"] == "unknown", r["score"]))
    if args.top > 0:
        results = results[: args.top]

    if args.format == "json":
        body = json.dumps(results, ensure_ascii=False, indent=2)
    elif args.format == "csv":
        body = render_csv(results)
    elif args.format == "html":
        if render_html is None:
            print("缺少 scripts/html_report.py，无法生成 HTML 报告", file=sys.stderr)
            return 2
        body = render_html(results, root, cfg, VERSION)
        if not args.out:
            args.out = f"baseline-report-{datetime.now().strftime('%Y%m%d-%H%M')}.html"
    else:
        body = render_md(results, root, cfg)

    if args.out:
        out_path = Path(args.out).expanduser().resolve()
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        out_path.write_text(body, encoding="utf-8")
        print(f"已写入 {out_path}（{len(results)} 个项目）")

        if args.format == "html":
            print()
            for r in results[:8]:
                mark = ("⚠ " + "/".join(GATE_LABELS[g] for g in r["gates"])) if r["gates"] else ""
                print(f"  {r['score']:>5.1f}  {r['band']:<5} {r['name']}  {mark}")
            if len(results) > 8:
                print(f"        … 还有 {len(results) - 8} 个，见报告")
            if args.open:
                try:
                    if sys.platform.startswith("win"):
                        os.startfile(str(out_path))
                    elif sys.platform == "darwin":
                        os.system(f'open "{out_path}"')
                    else:
                        os.system(f'xdg-open "{out_path}" >/dev/null 2>&1')
                except Exception as e:
                    print(f"（自动打开失败：{e}，手动打开上面那个路径即可）", file=sys.stderr)
    else:
        print(body)

    if args.json:
        Path(args.json).write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON 已写入 {args.json}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
