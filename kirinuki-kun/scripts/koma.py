"""縮小画像の一覧から、指定した時刻の前後だけを横1列に抜き出し、1枚にまとめる。通読用に画像の量を減らす。
使い方: python3 koma.py 画面フォルダ 出力.jpg 前秒 後秒 時刻 時刻 ...   例: ... 8 2 6:30 11:28.6   (1枚に10件まで)"""
import json, os, sys
from PIL import Image, ImageDraw
from common import sec
src, out, before, after = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
inf = os.path.join(src, "一覧.json")
c = json.load(open(inf, encoding="utf-8")) if os.path.exists(inf) else dict(every=2.0, width=256, cols=6, rows=5)
E, C = c["every"], c["cols"]; per = C * c["rows"]; n = int((before + after) / E) + 1
rows, miss, cache = [], set(), {}
for t in map(sec, sys.argv[5:]):
    r = []
    for k in range(n):
        q = max(0, round((t - before) / E) + k); m, i = divmod(q, per)
        p = os.path.join(src, f"{m//60}h{m%60:02}m.jpg")
        if p not in cache: cache[p] = Image.open(p) if os.path.exists(p) else None
        im = cache[p]
        if im is None: miss.add(os.path.basename(p)); r.append(None); continue
        w, h = im.width // C, im.height // c["rows"]
        r.append((im.crop((i % C * w, i // C * h, i % C * w + w, i // C * h + h)), abs(q * E - t) <= E / 2))
    rows.append(r)
w, h = c["width"], next(x[0].height for r in rows for x in r if x)
S = Image.new("RGB", (w * n, (h + 6) * len(rows)), "red")
for y, r in enumerate(rows):
    for x, z in enumerate(r):
        if not z: continue
        S.paste(z[0], (x * w, y * (h + 6)))
        if z[1]: ImageDraw.Draw(S).rectangle((x * w, y * (h + 6), x * w + w - 1, y * (h + 6) + h - 1), outline="yellow", width=4)
S.save(out, quality=85)
if miss: print("取り込んでいない画像:", *sorted(miss))
