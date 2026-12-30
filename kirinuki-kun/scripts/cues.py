"""字幕の一覧(jimaku.json)を読み、見所集のカットに合わせた時刻を決める。jimaku.py などが使う。"""
import os, sys
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from common import load, save, moved, sec
from settings import settings


def prepare(cfgp, OUT, opt=None):
    """使った一覧の写しを OUT に残し、字幕(Q)と、時刻を計算する道具をまとめて返す。"""
    c = load(cfgp); base = os.path.dirname(os.path.abspath(cfgp)); at = lambda p: os.path.join(base, p)
    SET = settings(cfgp, opt, at(c["douga"]) if c.get("douga") else None)
    c.setdefault("folder", SET["folders"]["video"]); c.setdefault("colors", {k: p["color"] for p in SET["cast"] if p.get("color") for k in (p["name"], p.get("call")) if k})
    os.makedirs(OUT, exist_ok=True)
    keep = os.path.abspath(os.path.join(OUT, c["name"] + "_jimaku.json"))   # 後から直せるように、使った一覧の写しを残す
    if keep != os.path.abspath(cfgp):
        mv = lambda p: moved(p, base, os.path.dirname(keep))
        save(keep, dict(c, xml=mv(c["xml"]), analysis=[mv(p) for p in c["analysis"]] if isinstance(c["analysis"], list) else mv(c["analysis"]), **({"douga": mv(c["douga"])} if c.get("douga") else {})))
    AN = c["analysis"] if isinstance(c["analysis"], list) else [c["analysis"]]
    D = [load(at(p)) for p in AN]
    R = [(d["segments"], d["speech"], d["voice_db"], d["step"], d.get("laugh", d.get("quiet_db", -46))) for d in D]
    root = ET.parse(at(c["xml"])).getroot(); sq = root.find("sequence")
    r = sq.find("rate"); fps = int(r.find("timebase").text) * (1000 / 1001 if r.find("ntsc").text == "TRUE" else 1)
    RATE = ET.tostring(r, encoding="unicode").strip()
    C = [tuple(int(k.find(t).text) for t in ("start", "end", "in", "out")) + (int(k.find("file").get("id").rsplit("-", 1)[1]) - 1,) for k in sq.find("media/video/track").findall("clipitem")]
    TOT = C[-1][1]
    if max(k[4] for k in C) >= len(R): sys.exit("見所集で使っている録画の数だけ、analysis に解析を並べる")
    jump = [b[0] for a, b in zip(C, C[1:]) if a[4] != b[4] or b[2] - a[3] > 15 * fps or b[2] < a[3]] + [TOT]   # 場面の変わり目
    def head(j, i):   # 先頭の語だけが無音の前に貼り付いた分を外した、発話の始まり
        S, SP = R[j][:2]
        w = S[i]["w"]; k = 0
        for q in range(min(3, len(w) - 1)):
            if w[q + 1][0] - w[q][1] > .45: k = q + 1
        t = w[k][0]
        for x, y in SP:
            if t < x < t + .6 and x < S[i]["e"]: return x
            if x <= t <= y and t - x < .35: return x
        return t
    def out(j, t, first):   # 元の時刻 -> 動画のコマ
        f = t * fps
        for s, e, a, b, n in C:
            if n == j and a <= f <= b: return round(s + f - a)
        d, v = min(((abs((a if first else b) - f), s if first else e) for s, e, a, b, n in C if n == j), default=(1e9, 0))
        if d > 1.5 * fps: sys.exit(f"元の{t:.1f}秒は動画に入っていない")
        return v
    def src(f):
        return next((((a + f - s) / fps, j) for s, e, a, b, j in C if s <= f < e), None)
    starts = [[head(j, i) for i in range(len(z[0])) if z[0][i]["w"]] for j, z in enumerate(R)]
    def linger(e, nx, top):   # 笑いが続く間は残す。次の発言、次の字幕、場面の変わり目で消す
        lim = min(nx, e + round(top * fps)); f, q, last = e, 0, e
        while f < lim:
            t, j = src(f); V, st, TH = R[j][2:]
            if f > e + 3 and any(t - 1 / fps < x <= t for x in starts[j]): last = f; break
            if V[min(int(t / st), len(V) - 1)] > TH: q, last = 0, f + 1
            else:
                q += 1
                if q > .6 * fps: break
            f += 1
        return min(lim, max(last, e) + round(.3 * fps))
    Q = []
    for q in c["cues"]:
        a, b, j = q["seg"][0], q["seg"][-1], q.get("src", 0)
        s = out(j, sec(q["start"]) if "start" in q else head(j, a), True)
        if Q and "start" not in q and s <= Q[-1]["s"]: s = max(s, out(j, R[j][0][a]["w"][0][0], True))     # 続けて話した2つの頭が、同じ声の始まりに重なったとき
        Q.append(dict(q, s=s, e=out(j, sec(q["end"]) if "end" in q else R[j][0][b]["w"][-1][1], False)))
    def check(L):
        for a, b in zip(L, L[1:]):
            if b["s"] <= a["s"]: sys.exit(f"字幕 {a['id']} と {b['id']} の順番か時刻がおかしい。順番を直すか、cues に start(元録画の時刻)を書く")
    def finish(L, others=()):   # others は、同時に出てよい別のトラックの字幕。その人が話し始めたら、笑いのための延長をやめる
        check(L)
        for k, q in enumerate(L):
            nx = min([L[k + 1]["s"] if k + 1 < len(L) else TOT] + [j for j in jump if j > q["s"]])
            n = len(q["text"].replace("\n", "")); e = min(nx, round(max(q["e"] + .35 * fps, q["s"] + max(.8, n / 9) * fps)))
            q["e"] = e if q.get("mode") == "black" else linger(e, min([nx] + [max(o["s"], e) for o in others if o["e"] > e]), 1.5 if q.get("mode") == "full" else 5) if e < nx else nx
    def tracks():
        """声のトラックを分けた録画で、字幕をトラックごとに分ける。{トラックの名前: 字幕}と注意の一覧を返す。
        cues に track があればそれを使う。なければ、発話の who か、その時間に一番長く声が出ていたトラックにする。"""
        T, note = {}, []
        for q in Q:
            V = D[q.get("src", 0)].get("voices") or {}; seg = R[q.get("src", 0)][0][q["seg"][0]:q["seg"][-1] + 1]
            k, w = q.get("track"), {x.get("who") for x in seg}
            if k and V and k not in V: sys.exit(f"字幕 {q['id']} の track「{k}」がない。使えるのは {'、'.join(V)}")
            if not V: k = "不明"; note.append(f"字幕 {q['id']}: トラックの分かれていない録画なので「不明」に入れた")
            if not k and len(w) == 1 and w <= set(V): k = w.pop()
            if not k:
                a = sec(q["start"]) if "start" in q else seg[0]["s"]; b = sec(q["end"]) if "end" in q else seg[-1]["e"]
                n = sorted(((sum(max(0, min(y, b) - max(x, a)) for x, y in iv), t) for t, iv in V.items()), reverse=True)
                k = n[0][1] if n[0][0] > 0 else "不明"
                if k == "不明" or len(n) > 1 and n[1][0] > n[0][0] * .5:
                    note.append(f"字幕 {q['id']}: 声が{'見つからない' if k == '不明' else '重なっている'}ので「{k}」に入れた。違えば cues に track を書く: {q['text'].replace(chr(10), '/')}")
            T.setdefault(k, []).append(dict(q))
        for L in T.values(): L.sort(key=lambda q: q["s"])
        for k, L in T.items(): finish(L, [o for t, M in T.items() if t != k for o in Q0 if o["id"] in {m["id"] for m in M}])
        seen = {}
        for k, L in T.items():
            for x in {q["who"] for q in L if q.get("who")}: seen.setdefault(x, []).append(k)
        note += [f"「{x}」の字幕が {'と'.join(ks)} の両方にある。who か track を確かめる" for x, ks in seen.items() if len(ks) > 1]
        names = list(dict.fromkeys(t for d in D for t in d.get("voices") or {}))
        note += [f"「{t}」の発言は動画に1つもないので、字幕のファイルを作らない" for t in names if t not in T]
        return {t: T[t] for t in names + ["不明"] if t in T}, note
    Q0 = [dict(q) for q in Q]     # finish で延ばす前の時刻
    def tc(f):
        ms = round(f / fps * 1000); return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
    return SimpleNamespace(c=c, root=root, sq=sq, fps=fps, RATE=RATE, C=C, TOT=TOT, Q=Q, out=out, finish=finish, tc=tc, tracks=tracks, D=D)
