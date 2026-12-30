"""叫びの候補から、だんだん速くなる連打の1場面を作る。
使い方: python3 renda.py 解析.json scenes.json 開始 終了 個数          例: ... 18:30 60:00 16
        python3 renda.py 解析.json scenes.json --at 18:31.2,20:05,...   自分で選んだ時刻(sakebi.pyの時刻)から作る
録画が複数のときは最後に --src 番号(sourcesの順、0から)を付け、解析.jsonもその録画のものを渡す。
ほかの場面で使う範囲を避け、似た声が続かないように選び、scenes.jsonに貼る1場面分を表示する。"""
import json, sys
from common import load, sec, hms
from sakebi import shouts
N = int(sys.argv.pop(sys.argv.index("--src") + 1)) if "--src" in sys.argv else 0
if "--src" in sys.argv: sys.argv.remove("--src")
d, cfg = load(sys.argv[1]), load(sys.argv[2])
if sys.argv[3] == "--at":
    allg = shouts(d); got = []
    for t in map(sec, sys.argv[4].split(",")):
        g = min(allg, key=lambda g: 0 if g["s"] <= t <= g["e"] else min(abs(g["s"] - t), abs(g["e"] - t)))
        ok = g["s"] - 1 <= t <= g["e"] + 1
        got.append(g if ok else dict(s=t, e=t + 1, at=t, kind="指定", text=""))
else:
    a, b, n = sec(sys.argv[3]), sec(sys.argv[4]), int(sys.argv[5])
    used = [(sec(r[0]), sec(r[1])) for s in cfg["scenes"] for r in s["ranges"] if (r[2] if len(r) > 2 else 0) == N]
    got = []
    for g in shouts(d, a, b):
        if any(p - 3 < g["at"] < q + 3 for p, q in used) or any(abs(g["at"] - h["at"]) < 8 for h in got): continue
        got.append(g)
        if len(got) == n: break
    if len(got) < n: print(f"注意: 条件に合う叫びは{len(got)}件しかない", file=sys.stderr)
    best = max(got, key=lambda g: g["score"], default=None)
    got.sort(key=lambda g: g["at"])
    if best: got.remove(best); got.append(best)     # 一番強い叫びを締めに置く
out = []
for k, g in enumerate(got):
    L = 1.3 - .75 * min(1, k / max(1, len(got) - 2))   # 1.3秒から0.55秒へ加速
    if k == len(got) - 1: L = max(1.8, min(3, g["e"] - g["at"] + .8))   # 最後は叫び終わりまで見せる
    s = max(g["s"], g["at"]) - min(.3, L * .3)         # 叫びの立ち上がりの直前から
    out.append([round(max(0, s), 2), round(max(0, s) + L, 2)] + ([N] if N else []))
    print(hms(s), f"{L:.2f}s", g["kind"], g["text"][:24], file=sys.stderr)
print(json.dumps({"title": "連打", "lead": 9, "rapid": True, "ranges": out}, ensure_ascii=False))
