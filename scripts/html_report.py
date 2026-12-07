#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTML 报告渲染：自包含单文件，零外部依赖，极简黑白灰。

设计约束（桌面阅读）：
- 不用彩色做强调。优先级靠灰度层级 + 字重 + 条长表达。
- 大留白，圆角克制，字距收紧。
- 正文栏宽控制在 920px，长行不超过 62ch。
"""

from datetime import datetime
from html import escape

DIM_ORDER = ("run", "verify", "context", "docs", "ops", "guard", "fresh")
DIM_LABELS = {
    "run": "可运行", "verify": "可验证", "context": "常驻上下文",
    "docs": "事实可查", "ops": "操作面", "guard": "护栏", "fresh": "新鲜度",
}
DIM_HINTS = {
    "run": "一条命令能不能起来",
    "verify": "改完三十秒能不能知道对不对",
    "context": "AGENTS.md 里有多少条是真知识",
    "docs": "有没有「查什么去哪」的索引",
    "ops": "有没有统一入口，把 N 步压成 1 步",
    "guard": "出错能不能回来",
    "fresh": "文档比代码旧多少",
}
GATE_TEXT = {"run": "起不来", "verify": "验不了"}


def _tone(score):
    if score >= 80:
        return "t1"
    if score >= 60:
        return "t2"
    if score >= 40:
        return "t3"
    return "t4"


def _short_path(path, keep=2):
    parts = [p for p in str(path).replace("\\", "/").split("/") if p]
    return "…/" + "/".join(parts[-keep:]) if len(parts) > keep else str(path)


CSS = """
:root{
  --ink:#161614;--ink2:#56564f;--ink3:#8c8c84;--ink4:#b6b6ae;
  --line:#e7e7e0;--line2:#f0f0ea;--bg:#fcfcfa;--surface:#fff;--track:#eeeeE7;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{
  margin:0;background:var(--bg);color:var(--ink);
  font:400 15px/1.65 -apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",
    "PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased;
  font-feature-settings:"tnum" 0;
}
main{max-width:920px;margin:0 auto;padding:72px 28px 104px}

/* ---- 头部 ---- */
header{margin-bottom:52px}
.eyebrow{
  font-size:12px;letter-spacing:.12em;text-transform:uppercase;
  color:var(--ink3);margin:0 0 14px
}
h1{font-size:34px;font-weight:500;letter-spacing:-.025em;line-height:1.2;margin:0 0 12px}
.meta{color:var(--ink3);font-size:13.5px;margin:0}
.meta code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;color:var(--ink2)}

/* ---- 结论 ---- */
.lede{
  font-size:19px;line-height:1.6;letter-spacing:-.012em;color:var(--ink);
  margin:0 0 30px;max-width:min(62ch,100%)
}
.lede strong{font-weight:500}
.lede code{
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.88em;
  background:#f2f2ec;padding:1px 6px;border-radius:4px;letter-spacing:0
}
.stats{display:flex;flex-wrap:wrap;gap:0;border-top:1px solid var(--line);padding-top:20px;margin:0 0 60px}
.stat{padding-right:44px;margin-right:0}
.stat:last-child{padding-right:0}
.stat b{display:block;font-size:24px;font-weight:500;letter-spacing:-.02em;line-height:1.1}
.stat span{font-size:12.5px;color:var(--ink3)}

/* ---- 区块 ---- */
section{margin-bottom:64px}
h2{
  font-size:13px;font-weight:500;letter-spacing:.1em;text-transform:uppercase;
  color:var(--ink3);margin:0 0 22px;padding-bottom:12px;border-bottom:1px solid var(--line)
}
h2 em{font-style:normal;color:var(--ink4);letter-spacing:0;text-transform:none;margin-left:8px}

/* ---- 总览表 ---- */
.tw{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{width:100%;border-collapse:collapse;font-size:14px}
th{
  text-align:left;font-weight:500;font-size:11.5px;letter-spacing:.06em;
  text-transform:uppercase;color:var(--ink3);padding:0 10px 11px 0;
  border-bottom:1px solid var(--line);white-space:nowrap
}
td{padding:13px 14px 13px 0;border-bottom:1px solid var(--line2);vertical-align:middle}
th.r,td.r{text-align:right;padding-right:22px}
tbody tr:last-child td{border-bottom:none}
.nm{font-weight:500;letter-spacing:-.01em}
.kind{color:var(--ink3);font-size:12.5px}
.num-cell{font-variant-numeric:tabular-nums;font-weight:500;letter-spacing:-.02em}
.tag{
  display:inline-block;font-size:11px;line-height:1.5;padding:2px 7px;
  border-radius:4px;background:#f1f1eb;color:#4c4c46;white-space:nowrap;
  margin:0 5px 2px 0
}
.tag.ghost{background:transparent;border:1px solid var(--line);color:var(--ink3)}
.dash{color:var(--ink4)}

/* ---- 风险 ---- */
.risks{list-style:none;margin:0;padding:0}
.risks li{
  padding:13px 0 13px 16px;border-left:2px solid var(--ink);
  margin-bottom:4px;font-size:14px;line-height:1.6
}
.risks li.med{border-left-color:#a9a9a1}
.risks li.low{border-left-color:#dadad2}
.risks li b{font-weight:500}
.risks li .pn{
  display:block;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  font-size:11.5px;color:var(--ink4);margin-bottom:3px;letter-spacing:0
}
.risks li .rt{font-weight:500;display:block}
.risks li span.why{display:block;font-size:12.5px;color:var(--ink3);margin-top:3px}

/* ---- 动手顺序 ---- */
ol.order{list-style:none;counter-reset:o;margin:0;padding:0}
ol.order li{
  counter-increment:o;display:grid;grid-template-columns:26px 1fr;
  gap:16px;align-items:baseline;padding:15px 0;border-bottom:1px solid var(--line2)
}
ol.order li:last-child{border-bottom:none}
ol.order li::before{
  content:counter(o);font-size:12px;color:var(--ink4);
  font-variant-numeric:tabular-nums
}
.act{font-size:14.5px;line-height:1.55}
.act b{font-weight:500}
.act code{
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;
  background:#f3f3ed;padding:1px 5px;border-radius:3px
}
.act p{margin:4px 0;color:var(--ink3);overflow-wrap:anywhere}
.next-project + .next-project{margin-top:24px}

/* ---- 项目卡片 ---- */
.card{
  background:var(--surface);border:1px solid var(--line);border-radius:14px;
  padding:26px 26px 22px;margin-bottom:16px
}
.card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;margin-bottom:6px}
.card-head h3{font-size:19px;font-weight:500;letter-spacing:-.02em;margin:0 0 4px}
.card-head .path{
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  font-size:12px;color:var(--ink4);margin:0;word-break:break-all
}
.card-score{text-align:right;flex-shrink:0}
.card-score .n{font-size:38px;font-weight:500;letter-spacing:-.035em;line-height:1;font-variant-numeric:tabular-nums}
.card-score .d{font-size:12px;color:var(--ink4);margin-left:2px}
.card-score .b{display:block;font-size:11.5px;color:var(--ink3);margin-top:5px}

.flag{
  display:flex;gap:10px;align-items:flex-start;
  font-size:13px;color:var(--ink2);background:#f7f7f2;
  border-radius:7px;padding:9px 12px;margin:16px 0 4px
}
.flag b{font-weight:500;color:var(--ink)}
.flag.plain{background:transparent;border:1px dashed var(--line);color:var(--ink3)}

.dims{margin-top:20px;display:grid;gap:9px}
.dim{display:grid;grid-template-columns:96px 1fr 34px;gap:14px;align-items:center}
.dim-name{font-size:12.5px;color:var(--ink2);white-space:nowrap}
.dim-name .wt{color:var(--ink4);font-size:10.5px;margin-left:3px;letter-spacing:.01em}
.track{height:3px;background:var(--track);border-radius:2px;overflow:hidden}
.track i{display:block;height:100%;border-radius:2px}
.dim-val{font-size:12px;text-align:right;color:var(--ink3);font-variant-numeric:tabular-nums}
.t1 i{background:#161614}
.t2 i{background:#6e6e66}
.t3 i{background:#a9a9a1}
.t4 i{background:#cfcfc7}
.t1 + .dim-val,.dim .t1v{color:#161614}

.ev{
  margin:16px 0 0;padding-top:14px;border-top:1px solid var(--line2);
  font-size:12.5px;line-height:1.7;color:var(--ink3)
}
.ev b{font-weight:500;color:var(--ink2);margin-right:6px}

/* ---- 页脚 ---- */
footer{
  margin-top:72px;padding-top:24px;border-top:1px solid var(--line);
  font-size:12.5px;line-height:1.8;color:var(--ink3)
}
footer p{margin:0 0 6px}
footer code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}

@media print{
  body{background:#fff}
  main{max-width:none;padding:0}
  .card{break-inside:avoid}
}
"""


def _stat_block(results):
    n = len(results)
    capped = sum(1 for r in results if r["capped"])
    good = sum(1 for r in results if r["score"] >= 70)
    items = [
        (str(n), "个项目"),
        (str(good), "70 分以上"),
        (str(capped), "被门槛卡住"),
    ]
    out = "".join(
        f'<div class="stat"><b>{v}</b><span>{k}</span></div>' for v, k in items)
    return f'<div class="stats">{out}</div>'


def _lede(results):
    if not results:
        return '<p class="lede">没有扫描到项目。</p>'
    capped = [r for r in results if r["capped"]]
    if capped:
        txt = (f'<strong>{len(capped)}</strong> 个项目卡在「起不来或验不了」——'
               f'其余维度分数再高也是纸面。')
    else:
        txt = "所有项目均通过本次扫描的门槛检查。"
    return f'<p class="lede">{txt}</p>'


def _risks(results):
    items = [(r["name"], x) for r in results for x in r.get("risks", [])]
    if not items:
        return ""
    lvl = {"high": 0, "med": 1, "low": 2}
    items.sort(key=lambda t: lvl.get(t[1]["level"], 9))
    lis = "".join(
        f'<li class="{escape(rk["level"])}">'
        f'<span class="pn">{escape(name)}</span>'
        f'<span class="rt">{escape(rk["title"])}</span>'
        f'<span class="why">{escape(rk["why"])}</span></li>'
        for name, rk in items)
    return ('<section><h2>风险<em>不是分数问题，是现在就该停手的</em></h2>'
            f'<ul class="risks">{lis}</ul></section>')


def _table(results):
    rows = []
    for r in results:
        gates = "".join(
            f'<span class="tag">{GATE_TEXT.get(g, g)}</span> ' for g in r["gates"]) or \
            '<span class="dash">—</span>'
        weak = "、".join(f'{DIM_LABELS[k]} {v}' for k, v in r["weakest"])
        rows.append(
            f'<tr><td class="nm">{escape(r["name"])}</td>'
            f'<td class="kind">{escape(r["kind"])}</td>'
            f'<td class="num-cell r">{r["score"]:.1f}</td>'
            f'<td>{escape(r["band"])}</td>'
            f'<td>{gates}</td>'
            f'<td class="kind">{weak}</td></tr>')
    head = ('<thead><tr><th>项目</th><th>类型</th>'
            '<th class="r">分数</th><th>档位</th>'
            '<th>卡点</th><th>最短板</th></tr></thead>')
    return f'<div class="tw"><table>{head}<tbody>{"".join(rows)}</tbody></table></div>'


def _next_steps(results):
    projects = []
    for r in results:
        steps = r.get("next_steps", [])
        if not steps:
            continue
        items = []
        for step in steps:
            files = "、".join(f'<code>{escape(f)}</code>' for f in step["files"])
            related = f'<p>相关文件 {files}</p>' if files else ""
            items.append(
                f'<li><div class="act"><b>{escape(step["title"])}</b>'
                f'<p>{escape(step["why"])}</p>{related}'
                f'<p>验收 {escape(step["accept"])}</p></div></li>')
        projects.append(
            f'<div class="next-project"><h3>{escape(r["name"])}</h3>'
            f'<ol class="order">{"".join(items)}</ol></div>')
    return "".join(projects) or '<p>当前证据未显示需要优先补强的事项。</p>'


def _card(r, weights, cap=60):
    tones = {k: _tone(r["scores"][k]) for k in DIM_ORDER}
    dims = []
    for k in DIM_ORDER:
        s = r["scores"][k]
        w = weights.get(k, 0)
        dims.append(
            f'<div class="dim"><span class="dim-name">{DIM_LABELS[k]}'
            f'<span class="wt"> {w}%</span></span>'
            f'<div class="track {tones[k]}"><i style="width:{max(s,2)}%"></i></div>'
            f'<span class="dim-val">{s}</span></div>')

    if r["capped"]:
        why = "、".join(GATE_TEXT.get(g, g) for g in r["gates"])
        if r["weighted"] >= cap:
            detail = f'加权 {r["weighted"]:.1f} 分，因「{why}」压到 {cap} 以下。'
        else:
            detail = f'因「{why}」触发封顶（上限 {cap}）；当前加权只有 {r["weighted"]:.1f}。'
        flag = (f'<div class="flag"><b>总分被压制</b>'
                f'<span>{detail}先解这个，别的才有意义。</span></div>')
    else:
        k, v = r["weakest"][0]
        flag = (f'<div class="flag plain"><span>未触发门槛。七项里最低的是'
                f' <b>{DIM_LABELS[k]}</b>（{v}/100）——{DIM_HINTS[k]}。</span></div>')

    # 证据优先展示「待处理」项：⚠ 才是要动手的，不是最短板那两个
    warns = []
    for k in DIM_ORDER:
        ws = [str(e) for e in r["evidence"][k] if str(e).startswith("⚠")]
        if ws:
            warns.append(f'{DIM_LABELS[k]}：{"；".join(ws[:3])}')
    if not warns:
        warns = [f'{DIM_LABELS[k]} {"；".join(r["evidence"][k][:3])}'
                 for k, _v in r["weakest"][:2] if r["evidence"][k]]
    ev = " · ".join(warns[:4])
    ev_html = f'<p class="ev"><b>待处理</b>{escape(ev)}</p>' if ev else ""

    meta = escape(r["kind"])
    lang = (r.get("main_lang") or "").strip()
    if lang and lang.lower() not in r["kind"].lower():
        meta += " · " + escape(lang)
    if r.get("truncated"):
        meta += " · 扫描被截断"

    return f"""<article class="card">
  <div class="card-head">
    <div>
      <h3>{escape(r["name"])}</h3>
      <p class="path">{escape(_short_path(r["path"]))}</p>
    </div>
    <div class="card-score">
      <span class="n">{r["score"]:.1f}</span><span class="d">/100</span>
      <span class="b">{escape(r["band"])} · {meta}</span>
    </div>
  </div>
  {flag}
  <div class="dims">{"".join(dims)}</div>
  {ev_html}
</article>"""


def render_html(results, root, cfg, version="1.2.0"):
    weights = cfg.get("weights", {})
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    cap = cfg.get("gate", {}).get("cap", 60)
    cards = "\n".join(_card(r, weights, cap) for r in results)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>项目基座体检 · {now}</title>
<style>{CSS}</style>
</head>
<body>
<main>
  <header>
    <p class="eyebrow">Baseline Audit</p>
    <h1>项目基座体检</h1>
    <p class="meta">扫描 <code>{escape(_short_path(root, 3))}</code> · {len(results)} 个项目 · {now}</p>
  </header>

  {_lede(results)}
  {_stat_block(results)}

  {_risks(results)}

  <section>
    <h2>下一步</h2>
    {_next_steps(results)}
  </section>

  <section>
    <h2>总览<em>满分 100</em></h2>
    {_table(results)}
  </section>

  <section>
    <h2>明细</h2>
    {cards}
  </section>

  <footer>
    <p>分数测的不是「文件在不在」，是 agent 在这个项目里要跑几次冤枉路。</p>
    <p><code>可运行</code> 或 <code>可验证</code> 低于阈值时，总分压缩到 {cap} 分以下——
       起不来、验不了，其余维度分数再高都是纸面。想关掉这个压制，把配置里的
       <code>gate.cap</code> 设成 100。</p>
    <p>不同类型用不同尺子：笔记库不评启动命令，静态页不评测试，游戏项目不评 CLI 运行。
       剔除不适用的维度后，剩余权重重归一。</p>
    <p>audit v{version} · 生成于 {now}</p>
  </footer>
</main>
</body>
</html>"""
