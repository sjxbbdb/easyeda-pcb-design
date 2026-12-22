"""Render original reviewed notes against lesson_cues.py JSON. No accounts or raw media."""
import argparse
from html import escape
import json
import math
from pathlib import Path
import re


STYLE = '*{box-sizing:border-box}body{font:16px/1.65 -apple-system,"PingFang SC",sans-serif;color:#152d3b;background:#f5f7f6;margin:0}main{margin:auto;max-width:1040px;padding:28px}h1,h2{letter-spacing:-.03em;line-height:1.3;margin:9px 0}h1{font-size:32px}h2{font-size:20px}header{padding:25px;background:#103947;color:white;border-radius:12px}header a{color:#9de5ce}header small{letter-spacing:.06em;color:#9de5ce}article{display:grid;grid-template-columns:175px 1fr;background:white;border:1px solid #d9e3e2;padding:21px;margin:12px 0;border-radius:12px;gap:10px}aside{color:#095f55;font-weight:650;font-variant-numeric:tabular-nums;padding-top:7px}aside small,.evidence{color:#496170;font-weight:400}p{margin:8px 0}a{color:#076858}div.links a{background:#e7f4ee;display:inline-block;border-radius:6px;text-decoration:none;font:14px/1.6 ui-monospace,monospace;padding:2px 8px;margin:3px 0}input,button{font:inherit;padding:6px 10px;accent-color:#076858}input[type=search]{max-width:53%;border:1px solid #b3c4c0;border-radius:6px;margin:16px 10px 2px 0}article[hidden]{display:none}@media(max-width:680px){article{grid-template-columns:1fr;padding:13px}main{padding:12px}h1{font-size:25px}header{padding:16px}}@media print{article{break-inside:avoid}nav{display:none}}@media(max-width:560px){main{padding:10px}header{padding:18px}nav{flex-wrap:wrap}h1{font-size:25px}article{grid-template-columns:1fr}input[type=search]{min-width:130px;max-width:45%}}'

JS = 'const q=document.querySelector("#q"),r=document.querySelector("#r");function update(){let n=0;for(const a of document.querySelectorAll("article")){a.hidden=(r.checked&&a.dataset.flag==="0")||!a.textContent.toLowerCase().includes(q.value.toLowerCase().trim());if(!a.hidden)n++}document.querySelector("output").textContent=" · "+n+" 段"}q.oninput=r.onchange=update;update()'

def when(t):
    m, s = divmod(int(t), 60)
    return f"{m:02d}:{s:02d}"


def finite(t):
    return type(t) in (int, float) and math.isfinite(t)


def render(timeline, notes):
    blocks, rows = timeline['blocks'], notes['sections']
    if not blocks or len(blocks) != len(rows):
        raise ValueError("incomplete review")
    url = notes['url']
    if not re.fullmatch(r"https://www\.bilibili\.com/video/BV[A-Za-z0-9]{10}/\?p=[1-9]\d*", url):
        raise ValueError("use the canonical BV episode URL")
    def text(s):
        if not isinstance(s, str) or not s.strip():
            raise ValueError("empty note")
        return escape(s)
    title = text(notes['title'])
    cards = []
    end = 0
    for b, row in zip(blocks, rows):
        a, z = b['start'], b['end']
        if not (finite(a) and finite(z) and a == end and a < z and row['start'] == a and row['end'] == z):
            raise ValueError("window changed")
        times = row['checked']
        if not times or any(not finite(t) or not a <= t < z for t in times) or times != sorted(set(times)):
            raise ValueError("reviewed timestamps required in each window")
        links = " ".join(f'<a href="{escape(url)}&amp;t={int(t)}" target="_blank" rel="noopener noreferrer">{when(t)}</a>' for t in times)
        cards.append(f'<article data-flag="{int(bool(b["flags"]))}"><aside>{when(a)} – {when(z)}<br>'
                     f'<small>{"二次转写" if b["flags"] else "首轮转写"} · {len(times)} 个画面</small></aside>'
                     f'<section><h2>{text(row["title"])}</h2><p>{text(row["action"])}</p>'
                     f'<p class="evidence">{text(row["judgement"])}</p><div class="links">{links}</div></section></article>')
        end = z
    if not finite(notes['duration']) or abs(end-notes['duration']) > 1.5:
        raise ValueError("incomplete duration")
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{STYLE}</style><main><header><small>PCB 研习　/　操作与证据</small><h1>{title}</h1>
<p><a href="{escape(url)}">{text(notes["author"])}</a>　{when(notes["duration"])} · {len(rows)} 段 · {sum(bool(b["flags"]) for b in blocks)} 段二次转写 · {sum(len(row["checked"]) for row in rows)} 个抽查画面</p>
<p>{text(notes["scope"])}</p></header>
<nav><input id="q" type="search" placeholder="筛选笔记" aria-label="筛选笔记"><label><input type="checkbox" id="r">仅二次转写</label><output></output></nav>
{''.join(cards)}<p>时间按钮跳转到原片。核对实铜与制造条件时另查工程、数据手册与板厂规则。</p></main><script>{JS}</script></html>'''


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('timeline', 'notes', 'out'):
        p.add_argument(k, type=Path)
    args=p.parse_args()
    html=render(json.loads(args.timeline.read_text()),json.loads(args.notes.read_text()))
    with args.out.open("x",encoding="utf-8") as out:
        out.write(html)
