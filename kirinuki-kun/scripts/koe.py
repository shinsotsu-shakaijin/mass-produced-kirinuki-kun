"""悲鳴など、言葉と判定されない大声も「声の区間」に加える。無言の短縮で悲鳴が消えるのを防ぐ。
対戦や複数人の配信で使う。声を分離した解析か、声のトラックを使った解析(voice_separated: true)が前提。
使い方: python3 koe.py 解析.json 出力.json"""
import json, sys
from common import load
d = load(sys.argv[1])
if not d.get("voice_separated"):
    sys.exit("声を分離していない解析では使えない。元の _解析.json をそのまま使う。悲鳴のある場面は lead を 99 にして、無言の短縮を止める")
V, st = d["voice_db"], d["step"]
iv, i = [list(x) for x in d["speech"]], 0
while i < len(V):
    j = i
    if V[i] >= -27:
        while j < len(V) and V[j] >= -31: j += 1
        if j - i >= 3: iv.append([i * st, j * st])
    i = max(j, i + 1)
m = []
for a, b in sorted(iv):
    if m and a <= m[-1][1] + .15: m[-1][1] = max(m[-1][1], b)
    else: m.append([a, b])
d["speech"] = [[round(a, 2), round(b, 2)] for a, b in m]
with open(sys.argv[2], "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False)
