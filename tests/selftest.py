#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自测：造三档完成度的样本项目，验证评分单调性与类型识别。

    python tests/selftest.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "scripts" / "audit.py"

FAILS = []


def check(cond, msg):
    if cond:
        print(f"  ok   {msg}")
    else:
        print(f"  FAIL {msg}")
        FAILS.append(msg)


def w(base: Path, rel: str, content: str):
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def build_samples(root: Path):
    # 完整项目：有入口、有单测、有真知识、有护栏
    good = root / "good-app"
    w(good, "package.json", json.dumps({
        "name": "good-app",
        "dependencies": {"next": "14.0.0"},
        "scripts": {"dev": "next dev", "test": "vitest run",
                    "lint": "eslint .", "typecheck": "tsc --noEmit"},
    }))
    w(good, "AGENTS.md", "\n".join([
        "# good-app",
        "## 上手",
        "`npm run dev`，端口 3000。",
        "## 反直觉的地方",
        "- `src/legacy/` 还在生产用，被 cron 调用，别删。",
        "- 改 schema 必须同时改 `migrations/001.sql` 和 `prisma/schema.prisma`，否则线上会挂。",
        "- 测试不能连真实库跑，会清表。",
    ]))
    w(good, "README.md", "# good-app\n\n" + "说明。" * 300)
    w(good, "docs/ARCHITECTURE.md", "# 架构\n")
    w(good, "docs/DATA-MODEL.md", "# 数据模型\n")
    w(good, "docs/index.md", "- [架构](ARCHITECTURE.md)\n- [数据模型](DATA-MODEL.md)\n")
    w(good, ".env.example", "DB_URL=\n")
    w(good, ".gitignore", ".env\nnode_modules\n")
    w(good, "migrations/001.sql", "select 1;\n")
    w(good, "src/main.ts", "export const a = 1;\n")
    w(good, "src/main.test.ts", "it('x', () => {});\n")
    w(good, "src/b.spec.ts", "it('y', () => {});\n")

    # 中等：能起来，但没上下文、没验收入口
    mid = root / "mid-app"
    w(mid, "package.json", json.dumps({
        "name": "mid-app", "dependencies": {"express": "4.0.0"},
        "scripts": {"dev": "node server.js"},
    }))
    w(mid, "server.js", "console.log(1);\n")

    # 裸奔：一个脚本
    bad = root / "bad-script"
    w(bad, "run.py", "print(1)\n")

    # 其他语言
    w(root / "gosvc", "go.mod", "module gosvc\n")
    w(root / "gosvc", "main.go", "package main\nfunc main(){}\n")
    w(root / "rustcli", "Cargo.toml", '[package]\nname="rustcli"\nversion="0.1.0"\n')
    w(root / "rustcli", "src/main.rs", "fn main(){}\n")
    for i in range(9):
        w(root / "notes", f"n{i}.md", f"# note {i}\n")


def run_audit(root: Path):
    out = subprocess.run(
        [sys.executable, str(AUDIT), "--root", str(root), "--format", "json"],
        capture_output=True, text=True, encoding="utf-8",
    )
    if out.returncode != 0:
        print(out.stderr, file=sys.stderr)
        raise SystemExit("扫描失败")
    return {r["name"]: r for r in json.loads(out.stdout)}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="pba-selftest-"))
    try:
        build_samples(tmp)
        res = run_audit(tmp)

        print("发现项目：")
        check(len(res) == 6, f"应发现 6 个项目，实际 {len(res)}")

        print("\n类型识别：")
        for name, want in (("good-app", "web-app"), ("mid-app", "node-service"),
                           ("gosvc", "go"), ("rustcli", "rust"), ("notes", "content")):
            got = res.get(name, {}).get("kind")
            check(got == want, f"{name} 应为 {want}，实际 {got}")

        print("\n分数单调性：")
        s_good = res["good-app"]["score"]
        s_mid = res["mid-app"]["score"]
        s_bad = res["bad-script"]["score"]
        check(s_good > s_mid > s_bad, f"应 good({s_good}) > mid({s_mid}) > bad({s_bad})")
        check(s_good >= 70, f"完整项目应达可用档，实际 {s_good}")

        print("\n门槛规则：")
        check(res["mid-app"]["capped"] is True, "mid 缺测试应被门槛压分")
        check("verify" in res["mid-app"]["gates"], "mid 的卡点应为 verify")
        check(res["notes"].get("gates") == [], "content 类型不应有卡点")

        print("\n不适用维度：")
        check(res["notes"]["score"] > 0, "笔记库不该因缺 run 得 0 分")

        print("\nHTML 报告：")
        hp = tmp / "report.html"
        p2 = subprocess.run(
            [sys.executable, str(AUDIT), "--root", str(tmp), "--format", "html",
             "--out", str(hp)],
            capture_output=True, text=True, encoding="utf-8",
        )
        gen = p2.returncode == 0 and hp.exists()
        check(gen, "报告生成成功")
        if gen:
            doc = hp.read_text(encoding="utf-8")
            check(doc.startswith("<!DOCTYPE html>"), "是完整 HTML 文档")
            check("</html>" in doc, "结构闭合")
            cards = doc.count('class="card"')
            check(cards == len(res), f"卡片数应与项目数一致（{cards} / {len(res)}）")
            check("None" not in doc and "{}" not in doc, "无未替换占位符")
            check('class="tw"' in doc, "表格有横向滚动容器")
            check("max-width:680px" in doc, "含移动端断点")

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f"{len(FAILS)} 项失败")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
