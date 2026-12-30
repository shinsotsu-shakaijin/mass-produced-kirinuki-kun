"""笑い声など、言葉と判定されない声も「声の区間」に加える。笑いが途中で刻まれるのを防ぐ。
会話や企画の配信で使う。声を分離した解析か、声のトラックを使った解析(voice_separated: true)が前提。
使い方: python3 warai.py 解析.json 出力.json
        python3 warai.py 解析.json --near 1:23:05 1:23:24   (指定した時刻の前後8秒の、音のある区間)"""
import json, sys
from common import load, hms, sec
d = load(sys.argv[1])
if not d.get("voice_separated"):
    sys.exit("声を分離していない解析では使えない。元の _解析.json をそのまま使う。笑いのある場面は lead を 99 にして、無言の短縮を止める")
V, st = d["voice_db"], d["step"]
TH = d.get("quiet_db", -46)   # 声のトラックを使った解析には、マイクの雑音に合わせた値がある
iv, i = [list(x) for x in d["speech"]], 0
while i < len(V):
    j = i
    while j < len(V) and V[j] >= TH: j += 1
    if j - i >= 2: iv.append([i * st, j * st])
    i = max(j, i + 1)
m = []
for a, b in sorted(iv):
    if m and a <= m[-1][1] + .25: m[-1][1] = max(m[-1][1], b)
    else: m.append([a, b])
if sys.argv[2] == "--near":
    for t in map(sec, sys.argv[3:]):
        print(hms(t), "|", " ".join(f"{hms(a)}-{hms(b)}" for a, b in m if b > t - 8 and a < t + 8))
else:
    d["speech"] = [[round(a, 2), round(b, 2)] for a, b in m]
    d["laugh"] = TH
    with open(sys.argv[2], "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False)
