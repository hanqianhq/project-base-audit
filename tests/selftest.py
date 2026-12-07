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
        "- 改接口要同时改 `migrations/001.sql` 和 `src/main.ts`，否则线上会挂。",
        "- 测试不能连真实库跑，会清表。",
    ]))
    w(good, "README.md", "# good-app\n\n" + "说明。" * 300)
    w(good, "docs/ARCHITECTURE.md", "# 架构\n")
    w(good, "docs/DATA-MODEL.md", "# 数据模型\n")
    w(good, "docs/index.md", "- [架构](ARCHITECTURE.md)\n- [数据模型](DATA-MODEL.md)\n")
    w(good, ".env.example", "API_KEY=\n")
    w(good, ".gitignore", ".env\nnode_modules\n")
    w(good, "migrations/001.sql", "select 1;\n")
    w(good, ".github/workflows/ci.yml", """name: CI
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - name: TODO post-deploy smoke and rollback
        run: |
          # Run readiness and rollback here later.
          echo "post-deploy smoke, rollback and readiness"
          npm run lint
      - uses: actions/checkout@v4
        with:
          run: kubectl apply -f ignored.yml
""")
    w(good, "src/main.ts", "export const a = 1;\n")
    w(good, "src/legacy/old.ts", "export const legacy = 1;\n")
    w(good, "src/main.test.ts", "it('x', () => {});\n")
    w(good, "src/b.spec.ts", "it('y', () => {});\n")
    w(good, "scripts/build.sh", "#!/bin/bash\nnpm run check\nnpm run build\n")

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
    w(bad, ".env.local", "APP_TOKEN=unknown-fixture-only\n")

    # 其他语言
    w(root / "gosvc", "go.mod", "module gosvc\n")
    w(root / "gosvc", "main.go", "package main\nfunc main(){}\n")
    w(root / "rustcli", "Cargo.toml", '[package]\nname="rustcli"\nversion="0.1.0"\n')
    w(root / "rustcli", "src/main.rs", "fn main(){}\n")
    for i in range(9):
        w(root / "notes", f"n{i}.md", f"# note {i}\n")

    # 仓库根目录：默认只认 root，内部 packages 需要显式 --include-nested
    mono = root / "mono"
    (mono / ".git").mkdir(parents=True)
    w(mono, "package.json", json.dumps({
        "name": "mono", "dependencies": {"vite": "5"},
        "scripts": {"dev": "vite", "test": "vitest run"},
    }))
    w(mono, "src/main.ts", "export const root = 1;\n")
    w(mono, "packages/api/package.json", json.dumps({
        "name": "mono-api", "scripts": {"test": "pytest"},
    }))
    w(mono, "packages/api/main.py", "print('api')\n")

    # 上下文爆炸：篇幅超预算 + 说教 + 引用的路径全都不存在
    bloated_lines = ["# 规范", ""]
    bloated_lines += [f"你应该始终遵循第 {i} 条规范，保持代码风格一致。"
                      for i in range(200)]
    bloated_lines += ["- 入口在 `src/app/entry.ts`",
                      "- 路由在 `src/routes/all.ts`",
                      "- 配置在 `config/app.yml`",
                      "- 工具在 `src/utils/kit.ts`",
                      "- 类型在 `src/types/model.ts`"]
    bloated_lines += [f"补充第 {i} 行：请尽量保持可维护。" for i in range(120)]
    w(root / "bloated", "AGENTS.md", "\n".join(bloated_lines))
    w(root / "bloated", "package.json", json.dumps({
        "name": "bloated", "dependencies": {"next": "14"},
        "scripts": {"dev": "next dev"}}))
    w(root / "bloated", "src/main.ts", "export const a=1\n")

    # 有数据库但没有查询入口
    w(root / "nopipe", ".env.example",
      "DATABASE_URL=postgres://user:pass@prod/app\n")
    w(root / "nopipe", ".gitignore", ".env\n")
    w(root / "nopipe", "prisma/schema.prisma", 'generator client {}\n')
    w(root / "nopipe", "package.json", json.dumps({
        "name": "nopipe", "dependencies": {"next": "14", "@prisma/client": "5"},
        "scripts": {"dev": "next dev"}}))
    w(root / "nopipe", "src/index.ts", "export {}\n")

    # 根仓库的数据库证据可能在 backend 子目录，查询入口可能在 scripts 子目录
    nested_db = root / "nested-db"
    w(nested_db, "package.json", json.dumps({
        "name": "nested-db", "scripts": {"dev": "node server.js"},
    }))
    w(nested_db, "backend/.env.example", "DATABASE_URL=postgres://readonly@example/db\n")
    w(nested_db, "scripts/live_query.py", "# read-only query entry\n")
    w(nested_db, "AGENTS.md", "生产数据只允许通过 `scripts/live_query.py` 只读查询。\n")
    w(nested_db, ".gitignore", ".env\n")

    # 路由与裸文件名不算失效路径；AGENTS/CLAUDE 各写各的要报；hooks 要认
    rt = root / "routes-app"
    w(rt, "package.json", json.dumps({
        "name": "routes-app", "dependencies": {"vite": "5"},
        "scripts": {"dev": "vite", "test": "vitest run", "check": "tsc -p tsconfig.json --noEmit"}}))
    w(rt, "scripts/build.sh", "#!/bin/bash\nnpm run check\nnpm test\nnpm run build\n")
    w(rt, "src/pages/App.tsx", "export {}\n")
    w(rt, "src/lib/api.ts", "export {}\n")
    w(rt, "AGENTS.md", "\n".join([
        "# routes-app",
        "- 路由 `/recharge/*`、`/ledger/*`、`/pool/*`、`/api/:id` 不要改名，否则外链会挂。",
        "- 入口 `App.tsx`，接口集中在 `src/lib/api.ts`，不要在组件里直接 fetch。",
        "- 页面在 `src/pages/`。",
        "- 规则正本在 `.agents/rules/project.md`。",
    ]))
    w(rt, "CLAUDE.md", "# 另一套规则\n- 完全不同的内容\n- 再来一条\n")
    w(rt, ".claude/settings.json", json.dumps({
        "hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [
            {"type": "command", "command": "npx tsc --noEmit"}]}]},
        "permissions": {"deny": ["Read(./.env)", "Bash(git push --force:*)"]}}))
    w(rt, ".claude/skills/release/SKILL.md", "---\nname: release\n---\n")
    w(rt, ".agents/rules/project.md", "- 规则正本\n")
    w(rt, ".agents/skills/dsh-release/SKILL.md", "---\nname: dsh-release\n---\n")
    w(rt, ".github/workflows/release.yml", """name: Release
jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - run: bash scripts/deploy.sh
      - run: |
          kubectl rollout status deployment/web
          curl -fsS https://example.test/api/health
          echo "Done" >> "$GITHUB_STEP_SUMMARY"
      - run: kubectl rollout undo deployment/web
""")
    if shutil.which("git"):
        w(rt, ".env.production", "VITE_MOCK_MODE=false\nVITE_APP_API_BASE_URL=/api\n")
        w(rt, "backend/.gitignore", ".env.local\n.env\n")
        w(rt, "backend/.env.local", "API_KEY=local-fixture-only\n")
        w(rt, "backend/.env", "API_KEY=tracked-fixture-only\n")
        w(rt, "worker/.env", "API_KEY=untracked-fixture-only\n")
        w(rt, "worker/.env.production", "VITE_API_KEY=tracked-vite-fixture-only\n")
        subprocess.run(["git", "init", "-q", str(rt)], check=True)
        subprocess.run(["git", "-C", str(rt), "add", "-f", ".env.production",
                        "backend/.env", "worker/.env.production"], check=True)
    try:
        (rt / ".dsh" / "skills").mkdir(parents=True, exist_ok=True)
        os.symlink("../../.agents/skills/dsh-release", rt / ".dsh" / "skills" / "dsh-release")
    except OSError:
        pass


def run_audit(root: Path, *extra):
    out = subprocess.run(
        [sys.executable, str(AUDIT), "--root", str(root), "--format", "json", *extra],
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
        check(len(res) == 11, f"应发现 11 个项目，实际 {len(res)}")

        print("\n项目边界：")
        check("mono" in res, "仓库根目录应被识别")
        check(not any("mono-api" == k for k in res),
              "默认不应把仓库内部 package 重复列出")
        nested = run_audit(tmp / "mono", "--include-nested")
        check("api" in nested, "--include-nested 应发现内部 package")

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

        print("\n能力摘要：")
        caps = res["good-app"]["capabilities"]
        check(caps["run"]["available"] is True, "能力摘要应标记 run")
        check(caps["verify"]["available"] is True, "能力摘要应标记 verify")
        check(caps["data_read"]["database_detected"] is False,
              "无数据库时能力摘要应保持关闭")
        check(res["nopipe"]["capabilities"]["data_read"]["database_detected"] is True,
              "能力摘要应识别数据库")
        nested_data = res["nested-db"]["capabilities"]["data_read"]
        check(nested_data["database_detected"] is True,
              "根仓库应聚合子目录的数据库证据")
        check(nested_data["entrypoint_detected"] is True and nested_data["readonly_declared"] is True,
              "根仓库应识别子目录只读查询入口")
        check(caps["agent_harness"]["skills"] == 0,
              "没有项目 skill 时能力摘要应为 0")
        check(caps["ci"] is True, "隐藏的 .github 配置应被识别为 CI")
        check(caps["release"]["workflow"] is True, "保留已有的 workflow 发现结果")
        check(caps["release"].get("deployment_detected") is False,
              "CI workflow 不应被识别为发布 workflow")
        check(caps["release"]["post_deploy_smoke"] is False,
              "注释、步骤名和日志不能充当发布后冒烟")
        check(not caps["release"]["rollback"] and not caps["release"]["readiness"],
              "注释和日志不能充当回滚或 readiness")
        check(caps["verify"]["build_gate"] == {"path": "scripts/build.sh", "calls_test": False},
              "构建脚本未直接引用已有测试时保留待复核证据")
        check(res["good-app"]["next_steps"][0]["title"] == "复核构建的测试门禁",
              "构建测试门禁的复核排在普通优化之前")
        rt_verify = res["routes-app"]["capabilities"]["verify"]
        check(rt_verify["build_gate"]["calls_test"] is True
              and "npm run check（tsc --noEmit）" in rt_verify["evidence"],
              "识别已有构建测试和 check 脚本里的类型检查")
        release = res["routes-app"]["capabilities"]["release"]
        check(release.get("deployment_detected") is True, "识别执行部署的 workflow")
        check(all(release[key] for key in ("post_deploy_smoke", "readiness", "rollback", "summary")),
              "识别发布 workflow 中实际调用的冒烟、readiness、回滚和摘要")
        check(res["good-app"]["audit_quality"]["complete"] is True,
              "完整扫描应标记 skill 扫描质量正常")
        good_project_findings = res["good-app"]["findings"]["project_findings"]
        check(not any(x["severity"] == "high" for x in good_project_findings),
              "合规项目不应产生高风险项目问题")
        check(set(res["nopipe"]["findings"]) == {
            "skill_findings", "project_findings", "interaction_findings",
            "verification_needed"}, "结果应按责任归属分组")

        print("\n门槛规则：")
        check(res["mid-app"]["capped"] is True, "mid 缺测试应被门槛压分")
        check("verify" in res["mid-app"]["gates"], "mid 的卡点应为 verify")
        check(res["notes"].get("gates") == [], "content 类型不应有卡点")

        print("\n不适用维度：")
        check(res["notes"]["score"] > 0, "笔记库不该因缺 run 得 0 分")

        print("\n上下文税：")
        ctx_b = res["bloated"]["scores"]["context"]
        ctx_g = res["good-app"]["scores"]["context"]
        check(ctx_b < 45, f"爆炸型 AGENTS.md 应低分，实际 {ctx_b}")
        check(ctx_g >= 70, f"合规 AGENTS.md 应高分，实际 {ctx_g}")

        print("\n风险识别：")
        bt = [x["title"] for x in res["bloated"]["risks"]]
        check(any("路径" in t for t in bt), "识别出文档引用的路径已失效")
        check(any("行" in t for t in bt), "识别出上下文过长")
        nt = [x["title"] for x in res["nopipe"]["risks"]]
        check(any("查询入口" in t for t in nt), "识别出有库无查询通道")
        check(res["good-app"]["risks"] == [], "合规项目不应有红旗")
        unknown_env = res["bad-script"]
        check(unknown_env["env_git"]["unknown"] == [".env.local"] and not unknown_env["risks"],
              "无 Git 证据的环境文件标为待复核")

        print("\n路径误报与 agent 护栏：")
        ra = res["routes-app"]
        if shutil.which("git"):
            env_risks = {x["title"]: x.get("files", []) for x in ra["risks"]
                         if ".env" in x["title"]}
            check(env_risks == {"Git 已跟踪可能含凭据的 .env":
                                ["backend/.env", "worker/.env.production"],
                                "可能含凭据的 .env 未被忽略": ["worker/.env"]},
                  "通过 Git 区分已跟踪、未忽略与已忽略文件，排除公开 Vite 配置")
            check("fixture-only" not in json.dumps(ra),
                  "报告只展示环境文件路径")
        check(ra["context_meta"]["dead_refs"] == [],
              f"路由/裸文件名不应算失效，实际 {ra['context_meta']['dead_refs']}")
        rt_titles = [x["title"] for x in ra["risks"]]
        check(not any("路径" in t for t in rt_titles), "不应报路径失效红旗")
        check(any("CLAUDE" in t for t in rt_titles), "识别出 AGENTS.md 与 CLAUDE.md 各写各的")
        gev = " ".join(ra["evidence"]["guard"])
        check("hooks" in gev and "拒绝规则" in gev, "guard 认出 hooks 和拒绝规则")
        check("skills" in " ".join(ra["evidence"]["ops"]), "ops 认出项目 skills")
        harness = ra["capabilities"]["agent_harness"]
        check(harness["rules"] == 1, "识别项目规则正本")
        check(".dsh/skills" in harness["skill_locations"], "识别 DSH 项目 skill 入口")
        check(harness["skills"] == 2, "跨工具软链接不应重复计算 skill")

        print("\n处方 --plan：")
        pp = subprocess.run(
            [sys.executable, str(AUDIT), "--root", str(tmp / "nopipe"), "--plan",
             "--format", "json"], capture_output=True, text=True, encoding="utf-8")
        plan = json.loads(pp.stdout) if pp.returncode == 0 else {}
        titles = " ".join(s["title"] for s in plan.get("steps", []))
        check("capabilities" in plan, "处方应携带能力摘要")
        check("AGENTS.md" in titles, "缺上下文时处方里有写 AGENTS.md")
        check("hooks" in titles, "缺 hooks 时处方里有配 hooks")
        check("测试" in titles, "缺验证时处方里有测试入口")
        check("只读查询" in titles, "有库无入口时处方第一条是只读查询入口")
        steps = res["nopipe"].get("next_steps", [])
        check(0 < len(steps) <= 3 and steps == plan.get("steps", [])[:3],
              "默认报告复用处方的前三项动作")
        check(bool(steps) and all(s["files"] and s["why"] and s["accept"] for s in steps),
              "下一步带候选文件、理由和验收标准")

        md = subprocess.run(
            [sys.executable, str(AUDIT), "--root", str(tmp / "nopipe")],
            capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
        check("## 下一步" in md and "建只读查询入口" in md and "验收" in md,
              "Markdown 默认显示下一步和验收方式")

        print("\nbootstrap：")
        bp = subprocess.run(
            [sys.executable, str(AUDIT), "--root", str(tmp / "nopipe"), "--bootstrap",
             "--format", "json"], capture_output=True, text=True, encoding="utf-8")
        bootstrap = json.loads(bp.stdout) if bp.returncode == 0 else {}
        check(bootstrap.get("mode") == "bootstrap", "bootstrap 输出应标记模式")
        check(bootstrap.get("bootstrap_contract", {}).get("write_policy") == "plan_only",
              "bootstrap 默认只出草案")
        check("run" in bootstrap.get("bootstrap_contract", {}).get("detected", {}),
              "bootstrap 合同应携带检测能力")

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
            check("max-width:920px" in doc, "正文栏宽受控")
            check("<h2>下一步" in doc and "建只读查询入口" in doc and "验收" in doc,
                  "HTML 默认显示下一步和验收方式")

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
