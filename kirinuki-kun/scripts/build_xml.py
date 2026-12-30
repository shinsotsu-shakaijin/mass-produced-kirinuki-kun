r"""場面の一覧から編集ソフトに取り込むXML(Final Cut Pro XML、xmeml バージョン4)を作り、切れ目を検査する。
使い方: python3 build_xml.py scenes.json 出力.xml [--settings settings.json]
scenes.json:
{"name": "英数字のタイムライン名",
 "folder": "D:\\kirinuki\\動画",   (録画の置き場所。省くと設定の folders.video を使う。どちらもないと、編集ソフトで再リンクを聞かれる)
 "sources": [{"analysis": "解析.json", "video": "英数字の動画名.mp4"}],
 "scenes": [{"title": "題", "type": "talk", "lead": 0.5, "ranges": [["1:14.2", "1:19.2"], ["5:00", "5:09", 1]]}]}
任意: scenesの各場面に "score"(1〜10)と "reason"、全体に "rejected": [{"title", "ranges", "score", "reason"}](不採用の候補)。
  出力と同じ場所に「出力名_候補.txt」ができる。拾い直すときは、rejected の1件を scenes へ移す。
  後から直せるように、使った scenes.json の写しも「出力名_scenes.json」として同じ場所に残す。
rangesの3つ目は録画の番号(省略時0)。leadは無言を縮めるとき次の声の前に残す秒数。省くと、設定にある type(story / battle / talk)の値、typeもなければ1.0。
声のトラックを分けた解析(stems がある)では、声とゲーム音を別々の音声の段に並べ、録画に付いている音は使わない。
  全体に "split_audio": false と書くか、設定の split_audio を false にすると、録画に付いている音(1番目のトラック)を使う。
rapid: true の場面(連打)は、声の途中で切っても注意を出さない。"""
import re, sys, os
from urllib.parse import quote
import xml.dom.minidom as M
from xml.sax.saxutils import escape
from common import load, save, moved, hms, sec
from settings import settings, take_option
TAIL = 0.4
opt = take_option(sys.argv)
cfg = load(sys.argv[1]); SET = settings(sys.argv[1], opt); out = sys.argv[2]; base = os.path.dirname(os.path.abspath(sys.argv[1]))
A = [load(os.path.join(base, s["analysis"])) for s in cfg["sources"]]
names = [s["video"] for s in cfg["sources"]]
folder = cfg.get("folder", SET["folders"]["video"]).replace("\\", "/").strip("/")
def url(n):
    return escape("file:///" + quote(folder, safe="/:") + "/" + quote(n)) if folder else escape(n)
for n in names + [cfg["name"]]:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", n):
        sys.exit(f"名前は英数字と . _ - だけにする: {n}")
if len(set(names)) != len(names):
    sys.exit("録画の名前が重複している")
def fps_of(d):
    n, m = d["source"]["video"]["fps"]; r = n / m; tb = round(r)
    if tb not in (24, 25, 30, 48, 50, 60, 120): sys.exit(f"特殊なフレームレート {n}/{m}: 最新の start.bat で解析し直し、できた写し(_cfr.mp4)を使う")
    if abs(r - tb) < 0.005: return tb, False, float(tb)
    if abs(r - tb * 1000 / 1001) < 0.02: return tb, True, tb * 1000 / 1001
    sys.exit(f"特殊なフレームレート {n}/{m}: 一定のフレームレートに変換してから使う")
F = [fps_of(d) for d in A]
if len({f[:2] for f in F}) > 1:
    sys.exit(f"録画ごとにフレームレートが違う: {F}。揃えてから使う")
tb, ntsc, fps = F[0]
warn = []
tot = []
for n, d in zip(names, A):
    L = d["audio_seconds"]; fr = d["source"]["video"]["frames"] or round(L * fps); tot.append(min(fr, round(L * fps)) if fr else round(L * fps))
    if abs(fr - L * fps) > max(3, fps * 0.2):
        warn.append(f"{n}: コマ数と長さが合わない(可変フレームレートの疑い)。後半で音がずれないか確認する")
clips = []
for k, sc in enumerate(cfg["scenes"], 1):
    if sc.get("type") and sc["type"] not in SET["types"]: sys.exit(f"場面{k}: 設定にない型 {sc['type']}")
    lead = float(sc.get("lead", SET["types"][sc["type"]]["lead"] if sc.get("type") else 1.0))
    for r in sc["ranges"]:
        a, b = sec(r[0]), sec(r[1]); j = r[2] if len(r) > 2 else 0
        if not 0 <= a < b: sys.exit(f"場面{k}: 範囲が不正 {r}")
        cur = a
        sp = [(max(x, a), min(y, b)) for x, y in A[j]["speech"] if y > a and x < b]
        for (_, y0), (x1, _) in zip(sp, sp[1:]):
            if x1 - y0 > TAIL + lead + 0.3:
                clips.append((k, j, cur, y0 + TAIL)); cur = x1 - lead
        clips.append((k, j, cur, b))
clips = [(k, j, round(a * fps), min(round(b * fps), tot[j])) for k, j, a, b in clips]
if any(a >= b for _, _, a, b in clips): sys.exit("長さが0以下、または録画の終わりを越える区間がある")
for k, j, a, b in clips:
    if A[j].get("laugh"):   # warai.py を通した解析は、音の大きさで切れ目を確かめる
        V, st = A[j]["voice_db"], A[j]["step"]
        for e, t, i in (("始まり", a / fps, int(a / fps / st)), ("終わり", b / fps, int(b / fps / st) - 1)):
            if 0 <= i < len(V) and V[i] > A[j]["laugh"] and not cfg["scenes"][k - 1].get("rapid"):
                warn.append(f"場面{k}の{e} {hms(t)}: 声か笑いの途中({V[i]}dB)")
        continue
    for e, t in (("始まり", a / fps), ("終わり", b / fps)):
        hit = [w for s in A[j]["segments"] for x, y, w in s["w"] if y - x < 1 and x + .08 < t < y - .08]
        v = any(x + .1 < t < y - .1 for x, y in A[j]["speech"])
        if v and not cfg["scenes"][k - 1].get("rapid"): warn.append(f"場面{k}の{e} {hms(t)}: 声の途中" + (f"「{hit[0]}」" if hit else ""))
use = sorted((j, a, b, k) for k, j, a, b in clips)
for p, q in zip(use, use[1:]):
    if p[0] == q[0] and q[1] < p[2] and p[3] != q[3]: warn.append(f"場面{p[3]}と場面{q[3]}が重複")
rate = f"<rate><timebase>{tb}</timebase><ntsc>{'TRUE' if ntsc else 'FALSE'}</ntsc></rate>"
def vs(d):
    v = d["source"]["video"]
    return f"<samplecharacteristics>{rate}<width>{v['width']}</width><height>{v['height']}</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance></samplecharacteristics>"
def au(d):
    return f"<samplecharacteristics><depth>16</depth><samplerate>{d['source']['audio'][0]['rate']}</samplerate></samplecharacteristics>"
split = cfg.get("split_audio", SET["split_audio"])
STEM = [d.get("stems", []) if split else [] for d in A]     # 録画ごとの、声とゲーム音のファイル
def items(kind):
    o, p, seen = "", 0, set()
    for i, (k, j, a, b) in enumerate(clips, 1):
        L = b - a; n = escape(names[j]); d = A[j]
        if kind == "v" and j not in seen:
            seen.add(j)
            snd = "" if STEM[j] else f'<audio>{au(d)}<channelcount>{d["source"]["audio"][0]["channels"]}</channelcount></audio>'
            f = f'<file id="file-{j+1}"><name>{n}</name><pathurl>{url(names[j])}</pathurl>{rate}<duration>{tot[j]}</duration><media><video>{vs(d)}</video>{snd}</media></file>'
        else: f = f'<file id="file-{j+1}"/>'
        src = "" if kind == "v" else "<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>"
        ln = "".join(f"<link><linkclipref>{t}-{i}</linkclipref><mediatype>{m}</mediatype><trackindex>1</trackindex><clipindex>{i}</clipindex></link>" for t, m in (("v", "video"), ("a", "audio"))) if not STEM[j] else ""
        o += f'<clipitem id="{kind}-{i}"><name>{n}</name><enabled>TRUE</enabled><duration>{tot[j]}</duration>{rate}<start>{p}</start><end>{p+L}</end><in>{a}</in><out>{b}</out>{f}{src}{ln}</clipitem>\n'
        p += L
    return o, p
def lanes():   # 声とゲーム音を1段ずつ並べる。分けていない録画の音は、1段目に置く
    order = list(dict.fromkeys(s["name"] for z in STEM for s in z)); rows, p, seen, n = [""] * len(order), 0, set(), 0
    for i, (k, j, a, b) in enumerate(clips, 1):
        L = b - a; t = f"<enabled>TRUE</enabled><duration>{tot[j]}</duration>{rate}<start>{p}</start><end>{p+L}</end><in>{a}</in><out>{b}</out>"; p += L
        st = "<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>"
        if not STEM[j]:
            n += 1; nth = rows[0].count("<clipitem ") + 1
            ln = "".join(f"<link><linkclipref>{q}-{i}</linkclipref><mediatype>{m}</mediatype><trackindex>1</trackindex><clipindex>{c}</clipindex></link>" for q, m, c in (("v", "video", i), ("a", "audio", nth)))
            rows[0] += f'<clipitem id="a-{i}"><name>{escape(names[j])}</name>{t}<file id="file-{j+1}"/>{st}{ln}</clipitem>\n'
        for s in STEM[j]:
            q = order.index(s["name"]); fid = f"oto-{j+1}-{s['track']}"
            f = f'<file id="{fid}"/>' if fid in seen else f'<file id="{fid}"><name>{s["file"]}</name><pathurl>{url(s["file"])}</pathurl>{rate}<duration>{tot[j]}</duration><media><audio><samplecharacteristics><depth>16</depth><samplerate>{s["rate"]}</samplerate></samplecharacteristics><channelcount>{s["channels"]}</channelcount></audio></media></file>'
            seen.add(fid); rows[q] += f'<clipitem id="a{q+1}-{i}"><name>{s["file"]}</name>{t}{f}{st}</clipitem>\n'
    if n: warn.append("トラックを分けていない録画の音は、1段目に置いた。1段目の音量を変えると、その録画の音も変わる")
    return order, rows
v, D = items("v")
if any(STEM): order, a_ = lanes(); a_ = "<enabled>TRUE</enabled><locked>FALSE</locked></track><track>\n".join(a_)
else: order = []; a_, _ = items("a")
x = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4"><sequence id="sequence-1"><name>{cfg["name"]}</name><duration>{D}</duration>{rate}<timecode>{rate}<string>00:00:00:00</string><frame>0</frame><displayformat>NDF</displayformat></timecode><media>
<video><format>{vs(A[0])}</format><track>
{v}<enabled>TRUE</enabled><locked>FALSE</locked></track></video>
<audio><numOutputChannels>2</numOutputChannels><format>{au(A[0])}</format><track>
{a_}<enabled>TRUE</enabled><locked>FALSE</locked></track></audio></media></sequence></xmeml>
'''
M.parseString(x)
with open(out, "w", encoding="utf-8") as f: f.write(x)
if order: print("音声の段(上から):", " / ".join(order), "\n録画と同じ場所に置く音声:", "、".join(s["file"] for z in STEM for s in z), "\n1番目のトラックだけに入れた音(BGM、通知など)は、このXMLでは鳴らない\n")
p = 0
print("| # | 開始 | 秒 | 場面 | 元の時刻 |\n|---|---|---|---|---|")
for k, sc in enumerate(cfg["scenes"], 1):
    c = [z for z in clips if z[0] == k]; L = sum(b - a for *_, a, b in c) / fps
    print(f"| {k} | {hms(p)[:-2]} | {L:.0f} | {sc['title']} | {names[c[0][1]]} {hms(c[0][2]/fps)[:-2]} |"); p += L
src = sum(d["audio_seconds"] for d in A)
print(f"\n全長 {hms(p)} / 元 {hms(src)} = {p/src:.1%} / カット {len(clips)}")
goal, most = SET["length_minutes"]["target"], SET["length_minutes"]["max"]
if p > most * 60: warn.append(f"上限の{most:g}分を超えている。場面を外すまで渡さない")
elif p > goal * 60: warn.append(f"基本の{goal:g}分を超えている。単独で残す価値のある場面だけか確かめ、{goal:g}分に収めるなら外す場面を添える")
if len({(d["source"]["video"]["width"], d["source"]["video"]["height"]) for d in A}) > 1: warn.append("録画ごとに画面の大きさが違う。編集ソフトで表示の大きさを確かめる")
rej = cfg.get("rejected")
if rej is None: warn.append("rejected がない。見送った候補を書き、後から拾い直せるようにする")
def row(sc, mark):
    r = sc["ranges"]; j = r[0][2] if len(r[0]) > 2 else 0; L = sum(sec(q[1]) - sec(q[0]) for q in r)
    return (j, sec(r[0][0])), f"{mark} {names[j]} {hms(sec(r[0][0]))}〜{hms(sec(r[-1][1]))}(約{L:.0f}秒) 点数{sc.get('score', '-')} {sc['title']}" + (f"\n    理由: {sc['reason']}" if sc.get("reason") else "")
R = [row(z, "採用  ") for z in cfg["scenes"]] + [row(z, "不採用") for z in rej or []]
cand = os.path.splitext(out)[0] + "_候補.txt"
with open(cand, "w", encoding="utf-8-sig", newline="\r\n") as f:
    f.write(f"{cfg['name']} の候補一覧(時刻は元の録画、秒数は無言を詰める前)\n採用 {len(cfg['scenes'])}件 / 不採用 {len(rej or [])}件\n\n" + "\n".join(t for _, t in sorted(R, key=lambda z: z[0])) + "\n")
print(f"候補一覧: {cand}")
keep = os.path.splitext(out)[0] + "_scenes.json"
if os.path.abspath(keep) != os.path.abspath(sys.argv[1]):
    # 写しだけで作り直せるように、解析ファイルの場所を写しから見た形に直す
    to = os.path.dirname(os.path.abspath(keep))
    save(keep, dict(cfg, sources=[dict(s, analysis=moved(s["analysis"], base, to)) for s in cfg["sources"]]))
print(f"場面の記録: {keep}")
if not folder: warn.append("folder がないので、編集ソフトで再リンクを聞かれる")
print("\n".join("注意: " + w for w in warn) or "検査: 問題なし")
