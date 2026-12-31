#!/usr/bin/env python3
"""digest.json을 검사하고 정리본 HTML과 Markdown을 만든다.

사용법: python3 render.py <작업 폴더>
입력:   <폴더>/digest.json, meta.json, transcript.txt, thumb.txt(선택)
결과:   <폴더>/index.html, <폴더>/digest.md
오류가 있으면 파일을 만들지 않고 종료 코드 1로 끝난다. 경고는 출력만 한다.
"""
import html, json, re, sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # 윈도우 콘솔(cp949)에서 이모지 등이 섞여도 멈추지 않게 한다
    _s.reconfigure(encoding="utf-8", errors="replace")

GAP = 90  # 이보다 오래 인용되지 않은 구간은 누락 의심으로 알린다(초)


def fmt(sec):
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def walk(sec):
    """섹션 안의 (위치, 노드)를 영상 순서대로 돌려준다."""
    yield "", sec
    for i, sub in enumerate(sec.get("subs", []), 1):
        yield f".{i}", sub
        for it in sub.get("items", []):
            yield f".{i}", it
            for d in it.get("details", []):
                yield f".{i}", d
    for it in sec.get("items", []):
        yield "", it
        for d in it.get("details", []):
            yield "", d


def check(d, dur, starts):
    err, warn, times = [], [], []
    if d.get("mode") not in ("핵심", "딥 리서치"):
        err.append('mode는 "핵심" 또는 "딥 리서치"여야 합니다')
    if not d.get("glance"):
        err.append("glance(한눈에 보기)가 비어 있습니다")
    if len(d.get("compare", [])) not in (0, 2):
        err.append("compare는 비우거나 정확히 2개여야 합니다")
    if not d.get("sections"):
        err.append("sections가 비어 있습니다")
    prev = -1
    for n, sec in enumerate(d.get("sections", []), 1):
        if not sec.get("subs") and not sec.get("items"):
            err.append(f"섹션 {n}: subs나 items가 필요합니다")
        for pos, x in walk(sec):
            label = f"섹션 {n}{pos} '{(x.get('title') or x.get('text') or '')[:20]}'"
            t = x.get("t")
            if not (x.get("title") or x.get("text")):
                err.append(label + ": 내용이 없습니다")
            if type(t) is not int or not 0 <= t <= dur:
                err.append(f"{label}: t={t!r}는 0~{dur} 사이의 정수(초)여야 합니다")
                continue
            if t not in starts:
                warn.append(f"{label}: t={t}가 자막 줄의 시작 시각이 아닙니다")
            times.append(t)
        t = sec.get("t")
        if type(t) is int:
            if t < prev:
                warn.append(f"섹션 {n}: 앞 섹션보다 이른 시각입니다")
            prev = t
    if d.get("mode") == "딥 리서치" and not err:
        pts = sorted({0, dur, *times})
        for a, b in zip(pts, pts[1:]):
            if b - a > GAP:
                warn.append(f"{fmt(a)}~{fmt(b)} 구간이 정리에 없습니다. 자막을 다시 확인하세요")
    return err, warn


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#faf9f5,#1b1b18);--ink:light-dark(#20201c,#ecebe4);--mute:light-dark(#6d6c60,#a5a496);--card:light-dark(#f0eee7,#292924);--line:light-dark(#dddbd0,#3d3d36)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.7 Pretendard,"Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:860px;margin:auto;padding:48px 20px 96px}a{color:inherit}
header{display:grid;grid-template-columns:minmax(0,1fr) 180px;gap:28px;align-items:start}
header img{width:100%;border-radius:8px;display:block}
h1{font-size:clamp(28px,5vw,40px);line-height:1.25;margin:0 0 12px;text-wrap:balance}
h2{font-size:26px;line-height:1.4;margin:12px 0 20px}h3{font-size:20px;line-height:1.45;margin:36px 0 12px}
h3::before{content:"";display:block;width:32px;border-top:2px solid;margin-bottom:14px}
.meta{color:var(--mute);font-size:15px;margin:0}
nav{margin:44px 0;padding-bottom:36px;border-bottom:3px solid}nav ol{list-style:none;margin:0;padding:0}
nav li{display:flex;gap:16px;margin:10px 0;color:var(--mute)}nav a{text-decoration-color:var(--line);text-underline-offset:6px}nav a:hover{color:var(--ink)}
section{margin-top:72px;scroll-margin-top:16px}.glance{margin:0;padding-bottom:36px;border-bottom:1px solid var(--line)}
.n{display:inline-block;background:var(--ink);color:var(--bg);border-radius:6px;padding:2px 8px;font-size:14px;font-weight:700}
ol,ul{padding-left:28px;margin:0}li{margin:8px 0}li::marker{color:var(--mute)}
.d{list-style:lower-alpha}.glance ul{list-style:disc}
.t{display:inline-block;background:var(--card);color:var(--mute);border-radius:5px;padding:0 7px;margin-left:4px;font-size:13px;font-weight:400;line-height:1.7;text-decoration:none;vertical-align:2px;white-space:nowrap}
.t:hover{background:var(--ink);color:var(--bg)}a:focus-visible{outline:2px solid;outline-offset:3px}
.cmp{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:24px}.cmp div{background:var(--card);border-radius:4px;padding:20px 24px}.cmp p{margin:6px 0 0}
@media(max-width:600px){header,.cmp{grid-template-columns:minmax(0,1fr)}header img{max-width:260px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""


def build_html(d, m, thumb):
    e = html.escape
    url = m["url"]
    ts = lambda t: f'<a class="t" href="{e(url)}&amp;t={t}s" target="_blank" rel="noopener">{fmt(t)}</a>'

    def items(xs):
        out = "<ol>"
        for x in xs:
            det = x.get("details", [])
            body = f"<strong>{e(x['text'])}</strong>" if det else e(x["text"])
            sub = '<ol class="d">' + "".join(
                f"<li>{e(y['text'])} {ts(y['t'])}</li>" for y in det) + "</ol>" if det else ""
            out += f"<li>{body} {ts(x['t'])}{sub}</li>"
        return out + "</ol>"

    title = d.get("title") or m["title"]
    img = (f'<a href="{e(url)}" target="_blank" rel="noopener"><img src="{e(thumb)}" alt="영상 미리보기"></a>'
           if thumb.startswith("data:image/") else "")
    p = [f'<!DOCTYPE html>\n<html lang="ko"><head><meta charset="utf-8"><title>{e(title)}</title>',
         f'<meta name="claude:search" content="{e("유튜브 영상 정리본. 목차, 한눈에 보기, 타임스탬프가 달린 본문으로 구성된 읽기용 페이지. 주제: " + title)}">',
         f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body><main>',
         f'<header><div><h1>{e(title)}</h1><p class="meta">{e(m["channel"])} · {fmt(m["duration_sec"])} · {e(d["mode"])} · '
         f'<a href="{e(url)}" target="_blank" rel="noopener">원본 영상</a></p></div>{img}</header><nav aria-label="목차"><ol>']
    p += [f'<li><span>{i:02}</span><a href="#s{i}">{e(s["title"])}</a></li>'
          for i, s in enumerate(d["sections"], 1)]
    p.append('</ol></nav><section class="glance"><h2>한눈에 보기</h2><ol>')
    for g in d["glance"]:
        p.append(f"<li><strong>{e(g['point'])}</strong>"
                 + (f"<ul><li>{e(g['detail'])}</li></ul>" if g.get("detail") else "") + "</li>")
    p.append("</ol>")
    if d.get("compare"):
        p.append('<div class="cmp">' + "".join(
            f"<div><strong>{e(c['title'])}</strong><p>{e(c['text'])}</p></div>" for c in d["compare"]) + "</div>")
    p.append("</section>")
    for i, s in enumerate(d["sections"], 1):
        p.append(f'<section id="s{i}"><span class="n">{i:02}</span><h2>{e(s["title"])} {ts(s["t"])}</h2>')
        if s.get("items"):
            p.append(items(s["items"]))
        for j, x in enumerate(s.get("subs", []), 1):
            p.append(f'<h3>{i}.{j} {e(x["title"])} {ts(x["t"])}</h3>{items(x.get("items", []))}')
        p.append("</section>")
    return "\n".join(p) + "\n</main></body></html>\n"


def build_md(d, m):
    ts = lambda t: f"[{fmt(t)}]({m['url']}&t={t}s)"
    L = [f"# {d.get('title') or m['title']}", "",
         f"{m['channel']} · {fmt(m['duration_sec'])} · {d['mode']} · [원본 영상]({m['url']})", "", "## 목차", ""]
    L += [f"{i}. {s['title']}" for i, s in enumerate(d["sections"], 1)] + ["", "## 한눈에 보기", ""]
    for i, g in enumerate(d["glance"], 1):
        L.append(f"{i}. **{g['point']}**")
        if g.get("detail"):
            L.append(f"   - {g['detail']}")
    for c in d.get("compare", []):
        L += ["", f"> **{c['title']}**: {c['text']}"]

    def items(xs):
        for i, x in enumerate(xs, 1):
            det = x.get("details", [])
            L.append(f"{i}. " + (f"**{x['text']}**" if det else x["text"]) + " " + ts(x["t"]))
            L.extend(f"    - {y['text']} {ts(y['t'])}" for y in det)
    for i, s in enumerate(d["sections"], 1):
        L += ["", f"## {i:02}. {s['title']} {ts(s['t'])}", ""]
        items(s.get("items", []))
        for j, x in enumerate(s.get("subs", []), 1):
            L += ["", f"### {i}.{j} {x['title']} {ts(x['t'])}", ""]
            items(x.get("items", []))
    return "\n".join(L) + "\n"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    w = Path(sys.argv[1])
    d = json.loads((w / "digest.json").read_text("utf-8-sig"))
    m = json.loads((w / "meta.json").read_text("utf-8-sig"))
    starts = {int(x) for x in re.findall(r"^\[(\d+)\]", (w / "transcript.txt").read_text("utf-8-sig"), re.M)}
    err, warn = check(d, m["duration_sec"], starts)
    for x in warn:
        print("경고:", x)
    if err:
        sys.exit("\n".join("오류: " + x for x in err))
    th = w / "thumb.txt"
    (w / "index.html").write_text(build_html(d, m, th.read_text("utf-8") if th.exists() else ""), "utf-8")
    (w / "digest.md").write_text(build_md(d, m), "utf-8")
    print(f"완료: {w / 'index.html'}, {w / 'digest.md'} (경고 {len(warn)}건)")


if __name__ == "__main__":
    main()
