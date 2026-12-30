"""叫びの候補を、声の大きさ、跳ね上がり、高さ、張りから見つけて順位を付ける。
使い方: python3 sakebi.py 解析.json [開始 終了] [--top 60]
高さと張りは version 3 以降の解析にだけある。ない場合は音量と文字起こしで代用し、精度は落ちる。
種類は目安。高音=効果音やゲームの声の可能性 / 悲鳴=普段よりかなり高い / 叫び=大きく張った声 / 大声=早口の会話の可能性。最後は文脈と画面で決める。"""
import bisect, math, sys
from statistics import median
from common import load, sec, hms


def shouts(d, a=0, b=1e9):
    V, st = d["voice_db"], d["step"]
    H, B = d.get("pitch_hz") or [], d.get("bright") or []
    talk = sorted(v for v in V if v > -45)
    if not talk: return []
    base, high = median(talk), talk[int(len(talk) * .88)]
    f0 = median([h for h, v in zip(H, V) if h and v > -45] or [1])
    words = [w for s in d["segments"] for w in s["w"]]
    got, i = [], 0
    while i < len(V):
        if V[i] < high: i += 1; continue
        j = gap = i
        while j < len(V) and j - gap <= 2:       # 0.2秒までの途切れはつなぐ
            if V[j] >= high - 3: gap = j
            j += 1
        x, y = i, gap + 1; i = max(j, i + 1)
        if y - x < 3: continue
        s, e = x * st, y * st
        if s < a or s > b: continue
        # 長い塊は、一番大きい2秒で評価する
        n = min(20, y - x); k = max(range(x, y - n + 1), key=lambda q: sum(V[q:q + n]))
        loud = sum(sorted(V[k:k + n])[-5:]) / min(5, n)
        jump = loud - max(base - 6, median(V[max(0, x - 30):x] or [base]))   # 無言からの話し始めを、跳ね上がりと取り違えない
        hz = sorted(h for h in H[k:k + n] if h)
        top = hz[int(len(hz) * .75)] if len(hz) >= 3 else 0
        semi = 12 * math.log2(top / f0) if top else 0
        real = min(semi, 14) - max(0, top - 750) / 25   # 800Hzを超える高音は、効果音の残りやゲームの声が多いので下げる
        br = median(B[k:k + n]) if B else 0
        t0, t1 = k * st, (k + n) * st
        near = [w for w in words if w[1] > t0 and w[0] < t1]
        rate = sum(len(w[2].strip()) for w in near) / (t1 - t0)
        got.append(dict(s=round(s, 2), e=round(e, 2), at=round(t0, 2), loud=loud, jump=jump, semi=semi, real=real, hz=top, bright=br,
                        rate=rate, text="".join(w[2] for w in words if w[1] > s and w[0] < e)))
    def rank(key):
        v = sorted(g[key] for g in got)
        return lambda g: bisect.bisect_right(v, g[key]) / len(v)
    parts = [(rank("loud"), 1.0), (rank("jump"), .7)] + ([(rank("real"), 1.0), (rank("bright"), .6)] if H else [])
    for g in got:
        g["score"] = sum(f(g) * w for f, w in parts) / sum(w for _, w in parts) - min(.25, max(0, g["rate"] - 6) * .04)
        g["kind"] = "高音" if g["hz"] >= 800 else "悲鳴" if g["semi"] >= 7 else "大声" if g["rate"] > 7 else "叫び"
    return sorted(got, key=lambda g: -g["score"])


if __name__ == "__main__":
    d = load(sys.argv[1]); r = sys.argv[2:]; top = 60
    if "--top" in r: k = r.index("--top"); top = int(r[k + 1]); del r[k:k + 2]
    g = shouts(d, *(sec(x) for x in r[:2]))
    if not d.get("pitch_hz"): print("# 注意: 声の高さがない古い解析。start.bat で同じ録画を選び直すと測り直せる")
    print(f"# 候補{len(g)}件。時刻 長さ 点 種類 高さHz(普段との差) 音量 跳ね上がり 文字")
    for x in g[:top]:
        print(hms(x["s"]), f"{x['e']-x['s']:.1f}s {x['score']:.2f} {x['kind']} {x['hz']}({x['semi']:+.0f}) {x['loud']:.0f}dB +{x['jump']:.0f}", x["text"][:30])
