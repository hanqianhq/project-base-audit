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
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from html_report import render_html
except Exception:          # html_report.py 缺失时降级，不影响其他格式
    render_html = None

VERSION = "1.1.0"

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
            dirs[:] = [d for d in dirs if d not in ignore and not d.startswith(".git")]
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


def discover(root: Path, max_depth: int, ignore: set):
    root = root.resolve()
    found = []
    names, src, md = quick_probe(root)
    if is_project(names, src, md):
        found.append(root)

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

    return min(score, 100), hit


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


def check_context(prof: Profile):
    """常驻上下文里有多少条是「不说就会做错方向」的真知识。"""
    f, text = _read_agent_doc(prof.path)
    if f is None:
        return 0, ["缺 AGENTS.md"], {"lines": 0, "signal_ratio": 0.0, "file": ""}

    lines = [ln for ln in text.splitlines() if ln.strip()]
    n = len(lines)
    signal = sum(1 for ln in lines if SIGNAL_RE.search(ln))
    boiler = sum(1 for ln in lines if BOILERPLATE_RE.search(ln))
    concrete = len(re.findall(
        r"`[^`]*[/.][^`]*`|[`/][\w\-.]+/[\w\-./]+", text))
    ratio = (signal / n) if n else 0.0

    score, hit = 30, [f.name, f"{n} 行"]
    if 15 <= n <= 150:
        score += 20
        hit.append("长度在预算内")
    elif n > 200:
        hit.append("⚠ 过长，每轮加税")

    if ratio >= 0.25:
        score += 30
        hit.append(f"信号密度 {ratio:.0%}")
    elif ratio >= 0.10:
        score += 15
        hit.append(f"信号密度偏低 {ratio:.0%}")
    else:
        hit.append(f"⚠ 信号密度仅 {ratio:.0%}")

    if concrete >= 3:
        score += 20
        hit.append(f"{concrete} 处具体路径")
    if boiler >= 3:
        score -= 10
        hit.append("⚠ 套话偏多")

    return max(0, min(score, 100)), hit, {
        "lines": n, "signal_ratio": ratio, "file": str(f),
    }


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

    if score == 0:
        hit.append("缺统一入口")
    return min(score, 100), hit


def check_guard(prof: Profile):
    """出错时回不回得来。"""
    p = prof.path
    hit, score = [], 0

    if find_first(p, (".env.example", ".env.sample", ".env.template", ".env.dist")):
        score += 30
        hit.append(".env.example")

    gi = read_text(p / ".gitignore", 200_000)
    if re.search(r"^[./]*\.env", gi, re.MULTILINE) or re.search(r"^\*\.env", gi, re.MULTILINE):
        score += 25
        hit.append(".gitignore 挡住 .env")

    mig_dirs = ("migrations", "migrate", "db/migrate", "alembic", "prisma/migrations",
                "src/migrations", "database/migrations", "supabase/migrations")
    if any((p / d).is_dir() for d in mig_dirs):
        score += 25
        hit.append("有 migration")

    if ((p / ".github" / "workflows").is_dir() or (p / ".husky").is_dir()
            or (p / ".pre-commit-config.yaml").is_file()
            or (p / ".gitlab-ci.yml").is_file()):
        score += 20
        hit.append("CI/hooks")

    if score == 0:
        hit.append("缺护栏")
    return min(score, 100), hit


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

def audit_one(p: Path, cfg):
    prof = Profile(p, cfg["max_files"], set(cfg["ignore_dirs"]))
    kind = detect_kind(prof)

    run_s, run_h = check_run(prof)
    ver_s, ver_h = check_verify(prof)
    ctx_s, ctx_h, ctx_meta = check_context(prof)
    doc_s, doc_h = check_docs(prof)
    ops_s, ops_h = check_ops(prof)
    gd_s, gd_h = check_guard(prof)
    fr_s, fr_h = check_fresh(prof)

    scores = {"run": run_s, "verify": ver_s, "context": ctx_s, "docs": doc_s,
              "ops": ops_s, "guard": gd_s, "fresh": fr_s}
    evidence = {"run": run_h, "verify": ver_h, "context": ctx_h, "docs": doc_h,
                "ops": ops_h, "guard": gd_h, "fresh": fr_h}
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

    return {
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
        "files": len(prof.rels),
        "truncated": prof.truncated,
        "main_lang": prof.main_lang,
    }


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

    order = sorted(results, key=lambda r: (not r["capped"], -r["max_gain"]))
    L.append("## 动手顺序（按「补一下能涨多少」排，不按分数排）")
    L.append("")
    L.append("一个 20 分的项目补一条命令能跳到 50，比一个 85 分的补到 90 值钱得多。")
    L.append("")
    for i, r in enumerate(order[:10], 1):
        k, v = r["weakest"][0]
        L.append(f"{i}. **{r['name']}**（{r['score']} 分）— 先补 `{k}`（当前 {v}/100），"
                 f"预估 +{r['max_gain']:.0f} 分")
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
            L.append(f"**总分被压制**：加权 {r['weighted']}，因 " +
                     "、".join(GATE_LABELS[g] for g in r["gates"]) + " 压到阈值以下。")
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
    ap.add_argument("--only", default="", help="只看这些项目名，逗号分隔")
    ap.add_argument("--exclude", default="", help="排除这些项目名，逗号分隔")
    ap.add_argument("--top", type=int, default=0, help="只输出最差的 N 个")
    ap.add_argument("--format", default="md", choices=["md", "json", "csv", "html"],
                    help="输出格式；html 会生成自包含报告文件")
    ap.add_argument("--json", default="", help="额外落一份 JSON")
    ap.add_argument("--out", default="", help="结果写入文件（默认 stdout）")
    ap.add_argument("--open", action="store_true", help="html 生成后用浏览器打开")
    ap.add_argument("--config", default="", help="配置文件（JSON），覆盖权重/阈值/忽略目录")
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

    projects = discover(root, cfg["depth"], set(cfg["ignore_dirs"]))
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
