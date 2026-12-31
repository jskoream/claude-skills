#!/usr/bin/env python3
"""유튜브 자막을 타임스탬프와 함께 가져온다 (표준 라이브러리만 사용).

사용법: python3 fetch_transcript.py <URL 또는 영상 ID> --out <폴더> [--lang ko,en]
결과:   <폴더>/meta.json, <폴더>/transcript.txt ("[초] m:ss 문장")
종료 코드: 0 성공 / 2 링크 오류 / 3 자막 없음 / 4 접속 차단·영상 접근 불가
"""
import argparse, base64, html, json, re, sys, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # 윈도우 콘솔(cp949)에서 이모지 등이 섞여도 멈추지 않게 한다
    _s.reconfigure(encoding="utf-8", errors="replace")

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")


def die(code, msg):
    print(msg, file=sys.stderr)
    sys.exit(code)


def video_id(s):
    s = s.strip()
    if re.fullmatch(r"[\w-]{11}", s):
        return s
    u = urllib.parse.urlparse(s if "://" in s else "https://" + s)
    host = (u.hostname or "").lower()
    cand = ""
    if host == "youtu.be":
        cand = u.path.strip("/").split("/")[0]
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        cand = urllib.parse.parse_qs(u.query).get("v", [""])[0]
        m = re.match(r"/(?:shorts|live|embed|v)/([\w-]{11})", u.path)
        if not cand and m:
            cand = m.group(1)
    if not re.fullmatch(r"[\w-]{11}", cand):
        die(2, "유튜브 영상 링크가 아닙니다: " + s)
    return cand


def get(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": UA, "Accept-Language": "ko,en;q=0.8", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def fmt(sec):
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def player(vid):
    page = get("https://www.youtube.com/watch?v=" + vid).decode("utf-8", "replace")
    m = re.search(r'"INNERTUBE_API_KEY":\s*"([\w-]+)"', page)
    if not m:
        die(4, "유튜브 페이지를 정상적으로 받지 못했습니다(접속 차단 또는 확인 화면).")
    body = {"context": {"client": {"clientName": "ANDROID", "clientVersion": "20.10.38"}},
            "videoId": vid}
    return json.loads(get("https://www.youtube.com/youtubei/v1/player?key=" + m.group(1),
                          json.dumps(body).encode(), {"Content-Type": "application/json"}))


def pick(tracks, langs):
    # 원하는 언어 순서, 같은 언어면 사람이 만든 자막을 자동 생성보다 우선
    def rank(t):
        code = t.get("languageCode", "").split("-")[0]
        return (langs.index(code) if code in langs else len(langs), t.get("kind") == "asr")
    return min(tracks, key=rank)


def parse(xml):
    root, out = ET.fromstring(xml), []
    for e in root.iter():
        if e.tag == "p" and "t" in e.attrib:
            start = int(e.attrib["t"]) / 1000
        elif e.tag == "text" and "start" in e.attrib:
            start = float(e.attrib["start"])
        else:
            continue
        text = re.sub(r"\s+", " ", html.unescape("".join(e.itertext()))).strip()
        if text:
            out.append((start, text))
    return out


def merge(cues, window=10):
    """짧게 끊긴 자막을 약 10초 단위로 묶는다. 시각은 첫 조각의 시작이다."""
    out = []
    for start, text in cues:
        if out and start - out[-1][0] < window:
            out[-1][1] += " " + text
        else:
            out.append([start, text])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="ko,en")
    a = ap.parse_args()
    vid = video_id(a.url)
    try:
        p = player(vid)
        d = p.get("videoDetails", {})
        tracks = (p.get("captions", {}).get("playerCaptionsTracklistRenderer", {})
                  .get("captionTracks", []))
        if not tracks:
            st = p.get("playabilityStatus", {})
            if st.get("status") != "OK":
                die(4, f"영상을 열 수 없습니다: {st.get('status')} {st.get('reason', '')}")
            die(3, "이 영상에는 자막이 없습니다.")
        t = pick(tracks, a.lang.split(","))
        raw = get(t["baseUrl"])
        cues = parse(raw) if raw.strip() else []
    except (urllib.error.URLError, TimeoutError, ET.ParseError, json.JSONDecodeError) as e:
        die(4, f"유튜브 접속 또는 자막 해석 실패: {e}")
    if not cues:
        die(4, "자막 목록은 있으나 내용이 비어 있습니다(접속 제한일 수 있음).")
    thumb = ""
    try:
        thumb = "data:image/jpeg;base64," + base64.b64encode(
            get(f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg")).decode()
    except urllib.error.URLError:
        pass
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = {"video_id": vid, "url": "https://www.youtube.com/watch?v=" + vid,
            "title": d.get("title", ""), "channel": d.get("author", ""),
            "duration_sec": int(d.get("lengthSeconds") or 0),
            "caption_lang": t.get("languageCode"), "auto_caption": t.get("kind") == "asr"}
    (out / "thumb.txt").write_text(thumb, "utf-8")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    lines = [f"[{int(s)}] {fmt(s)} {x}" for s, x in merge(cues)]
    (out / "transcript.txt").write_text("\n".join(lines) + "\n", "utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"자막 {len(lines)}줄, 마지막 시각 {fmt(cues[-1][0])} → {out / 'transcript.txt'}")


if __name__ == "__main__":
    main()
