"""声を別のトラックに分けて録った動画から、声だけの音を作り、だれがいつ話したかを調べる。kaiseki.py から呼ばれる。
トラックの割り当ては、settings.json の voice_tracks(名前: トラックの番号)。番号は1から数える。"""
import os, re
import basho

SR, STEP = 16000, 0.1
GOAL = -27        # 声の大きさ(dB)をそろえる目安
LEAK = 10         # 声のトラックの音が、ゲーム音と同じ波形とみなす鋭さ。別々の声では、ふつう4〜8
QUIET = 2.0       # 声の合計がこの秒数より短いトラックは、声がないとみなす


def plan(info):
    """この録画で使う声のトラック {名前: 番号}。トラックが1本だけの録画と、割り当てた番号がない録画では空。"""
    n = len(info["audio"])
    return {k: v for k, v in basho.TRACKS.items() if v <= n} if n >= 2 else {}


def game(info, use):
    """この録画で使うゲーム音のトラックの番号。なければ0。"""
    n = basho.GAME
    return n if use and 1 < n <= len(info["audio"]) and n not in use.values() else 0


def same(x, y, side):
    """声のトラックの一部 x が、ゲーム音 y(前後に side だけ余白がある)の中にあるかを調べる。
    (波形の一致の鋭さ, 似ている度合い0〜1, 声のトラック側の遅れms)を返す。音量の違いや部屋の響きがあっても見つかる。"""
    import numpy as np
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    f = np.fft.rfftfreq(n, 1 / SR)
    band = (f > 200) & (f < 4000)
    X, Y = np.fft.rfft(x, n) * band, np.fft.rfft(y, n) * band
    C = Y * np.conj(X)
    size = np.abs(C)
    if size.max() < 1e-9:
        return 0.0, 0.0, 0
    r = np.fft.irfft(C / (size + 1e-9 * size.max()), n)[:2 * side + 1]
    k = int(np.abs(r).argmax())
    a, b = np.fft.irfft(X, n)[:len(x)], np.fft.irfft(Y, n)[k:k + len(x)]
    c = abs(float((a * b).sum())) / float(np.sqrt((a ** 2).sum() * (b ** 2).sum()) + 1e-12)
    return round(float(abs(r[k]) / (r.std() + 1e-12)), 1), round(c, 2), round((side - k) / SR * 1000)


def leaks(x, y, iv):
    """声の区間ごとに、ゲーム音と同じ音が入っていないか調べる。[[始まり, 終わり, 鋭さ, 似ている度合い, 遅れms]]"""
    import numpy as np
    side, out = SR // 2, []
    for a, b in iv:
        n = max(1, round((b - a) / 4))             # 長い区間は、約4秒ずつ調べる
        for k in range(n):
            s, e = a + (b - a) * k / n, a + (b - a) * (k + 1) / n
            i, j = int(s * SR), min(int(e * SR), len(x))
            if j - i < SR * 0.3:
                continue
            g = np.zeros(j - i + 2 * side, "float32")
            p, q = max(0, i - side), min(len(y), j + side)
            g[p - i + side:q - i + side] = y[p:q]
            out.append([round(s, 2), round(e, 2), *same(x[i:j], g, side)])
    return out


def read(path, numbers, size):
    """指定したトラックを、1番目のトラックと頭と長さをそろえて読む。{番号: 音}"""
    import av, numpy as np
    out = {}
    with av.open(str(path)) as c:
        st = c.streams.audio
        head = lambda s: float(s.start_time * s.time_base) if s.start_time else 0.0
        use, rs, pos = {}, {}, {}
        for n in numbers:
            s = st[n - 1]
            use[s.index] = n
            rs[n] = av.AudioResampler(format="s16", layout="mono", rate=SR)
            pos[n] = round((head(s) - head(st[0])) * SR)     # 録り始めのずれ
            out[n] = np.zeros(size, "float32")

        def put(n, f):
            for r in rs[n].resample(f):
                x = r.to_ndarray()[0].astype("float32") / 32768
                a, b = max(0, pos[n]), min(size, pos[n] + len(x))
                if b > a:
                    out[n][a:b] = x[a - pos[n]:b - pos[n]]
                pos[n] += len(x)

        for p in c.demux(*(st[n - 1] for n in numbers)):
            n = use[p.stream.index]
            try:
                frames = p.decode()
            except av.InvalidDataError:      # 壊れた部分は飛ばす
                continue
            for f in frames:
                f.pts = None
                put(n, f)
        for n in numbers:
            put(n, None)
    return out


def split(path, info, use, game):
    """声とゲーム音のトラックを、録画と同じ場所に1本ずつ書き出し、JSONに書く一覧を返す。前に書き出した物があれば使う。
    録画の音を変換せずに取り出す。取り出せない形式か、映像と頭がずれているときだけ、AACに変換してそろえる。"""
    import av, numpy as np
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem)      # 編集ソフトで開けるように、英数字の名前にする
    zero = info["video"].get("start", 0)
    jobs = [(n, k, f"voice{n}") for k, n in use.items()] + ([(game, "ゲーム音", f"game{game}")] if game else [])
    rows, todo = [], []
    for n, k, tag in jobs:
        a = info["audio"][n - 1]
        dst = path.with_name(f"{base}_{tag}.m4a")
        rows.append({"name": k, "track": n, "file": dst.name, "rate": a["rate"], "channels": a["channels"]})
        if not (dst.exists() and dst.stat().st_mtime >= path.stat().st_mtime):
            todo.append((n, dst, dst.with_name(dst.stem + "_作成中.m4a"), a["codec"] == "aac" and abs(a["start"] - zero) < 0.005, a))
    if todo:
        outs = {}
        try:
            with av.open(str(path)) as c:
                st = c.streams.audio
                for n, dst, tmp, plain, a in todo:
                    o = av.open(str(tmp), "w", format="mp4")
                    s = st[n - 1]
                    if plain:
                        t = o.add_stream_from_template(s)
                    else:
                        t = o.add_stream("aac", rate=a["rate"], layout="mono" if a["channels"] == 1 else "stereo")
                        t.bit_rate = 192000
                    outs[s.index] = dict(o=o, t=t, plain=plain, first=True, rs=None if plain else av.AudioResampler(format="fltp", layout=t.layout, rate=a["rate"]), at=0)

                def put(u, f):
                    for r in u["rs"].resample(f):
                        x = r.to_ndarray()
                        if f is not None and u["first"]:
                            u["first"] = False
                            gap = round((u["t0"] - zero) * r.sample_rate)
                            x = x[:, -gap:] if gap < 0 else np.concatenate([np.zeros((x.shape[0], gap), x.dtype), x], 1)
                        if not x.shape[1]:
                            u["first"], u["t0"] = True, u["t0"] + r.samples / r.sample_rate
                            continue
                        g = av.AudioFrame.from_ndarray(np.ascontiguousarray(x), format="fltp", layout=r.layout.name)
                        g.sample_rate, g.pts = r.sample_rate, u["at"]
                        u["at"] += x.shape[1]
                        u["o"].mux(u["t"].encode(g))

                for p in c.demux(*(st[n - 1] for n, *_ in todo)):
                    u = outs[p.stream.index]
                    if u["plain"]:
                        if p.dts is not None:
                            p.stream = u["t"]
                            u["o"].mux(p)
                        continue
                    try:
                        frames = p.decode()
                    except av.InvalidDataError:
                        continue
                    for f in frames:
                        if u["first"]:
                            u["t0"] = float(f.pts * f.time_base) if f.pts is not None else zero
                        f.pts = None
                        put(u, f)
                for u in outs.values():
                    if not u["plain"]:
                        put(u, None)
                        u["o"].mux(u["t"].encode(None))
                    u["o"].close()
                outs.clear()
            for _, dst, tmp, *_ in todo:
                os.replace(tmp, dst)
        finally:
            for u in outs.values():
                try:
                    u["o"].close()
                except Exception:
                    pass
            for _, _, tmp, *_ in todo:
                tmp.unlink(missing_ok=True)
    size = sum(path.with_name(r["file"]).stat().st_size for r in rows)
    print(f"  声とゲーム音を、別々の音声ファイルにしました({len(rows)}本、合計 {size / 1e6:.0f}MB)。録画と同じ場所にあります。")
    return rows


def merge(iv, gap=0.2):
    m = []
    for a, b in sorted(iv):
        if m and a <= m[-1][1] + gap:
            m[-1][1] = max(m[-1][1], b)
        else:
            m.append([a, b])
    return m


def voices(path, use, size, find, loud, game=0):
    """声のトラックを読み、大きさをそろえて1つに混ぜる。声が1つもなければ None。
    find は声の区間を、loud は0.1秒ごとの音量を求める関数。"""
    import numpy as np
    raw = read(path, sorted({*use.values(), *([game] if game else [])}), size)
    play, check = raw.pop(game) if game else None, {}
    got, silent, mixed, floor = {}, [], np.zeros(size, "float32"), []
    for name, n in use.items():
        x = raw.pop(n)
        iv = find(x) if np.abs(x).max(initial=0) > 1e-4 else []
        sec = sum(b - a for a, b in iv)
        print(f"  {n}番目のトラック({name}): 声 {sec / 60:.1f}分")
        if sec < QUIET:
            silent.append(name)
            continue
        if play is not None:
            check[name] = leaks(x, play, iv)
        db = np.array(loud(x), "float32")
        on = np.zeros(len(db), bool)
        for a, b in iv:
            on[int(a / STEP):int(np.ceil(b / STEP))] = True
        gain = float(np.clip(GOAL - np.median(db[on]), -15, 25))     # 小さい声の人も聞き取れるように、そろえる
        mixed += x * 10 ** (gain / 20)
        db += gain
        if (~on).sum() > 20:
            floor.append(float(np.percentile(db[~on], 50)))
        got[name] = [iv, db, on]
    if not got:
        return None
    # ほかの人のマイクに小さく漏れた声は、その人の発言としない
    top = np.max([np.where(on, db, -99) for _, db, on in got.values()], axis=0)
    who = {}
    for name, (iv, db, on) in got.items():
        mine = on & (db > top - 10)
        edge = np.flatnonzero(np.diff(np.r_[0, mine.astype(int), 0]))
        who[name] = [[round(float(a) * STEP, 2), round(float(b) * STEP, 2)] for a, b in merge([[a, b] for a, b in edge.reshape(-1, 2)], 2) if b - a >= 2]
    speech = [[round(a, 2), round(b, 2)] for a, b in merge([x for iv, _, _ in got.values() for x in iv])]
    return {"audio": np.clip(mixed, -1, 1), "speech": speech, "voices": who, "silent": silent,
            "leak_check": check, "leaks": {k: [r[:2] for r in v if r[2] >= LEAK] for k, v in check.items()},
            "game_db": loud(play) if play is not None else [],
            "quiet_db": round(min(-38, max([-46] + [f + 8 for f in floor])))}


def tell(check):
    """ゲーム音の混ざりを、画面に出す文にする。なければ空。"""
    out = []
    for name, v in check.items():
        hit = [r for r in v if r[2] >= LEAK]
        if not hit:
            continue
        at = "、".join(f"{int(r[0]) // 3600}:{int(r[0]) // 60 % 60:02}:{int(r[0]) % 60:02}" for r in hit[:5]) + (" など" if len(hit) > 5 else "")
        copy = sum(r[3] >= 0.9 and abs(r[4]) <= 2 for r in hit) > len(hit) / 2
        why = "OBSで、ゲーム音をこのトラックにも割り当てていないか確かめてください" if copy else "スピーカーの音をマイクが拾っている疑いがあります。ヘッドホンを使ってください"
        out.append(f"  注意: {name}のトラックに、ゲーム音と同じ音が{len(hit)}か所あります({at})。{why}。")
    return "\n".join(out)


def leaky(seg, iv):
    """その発話の声の半分以上に、ゲーム音が混ざっているか。"""
    s = [(a, b) for a, b, _ in seg["w"] if b > a] or [(seg["s"], seg["e"])]
    hit = lambda v: sum(max(0, min(b, y) - max(a, x)) for a, b in s for x, y in v)
    mine = [r for v in iv["voices"].values() for r in v]
    return hit([r for v in iv["leaks"].values() for r in v]) >= max(0.1, hit(mine) / 2)


def speaker(seg, who):
    """1つの発話を話した人。ほかの人の声も4分の1以上あれば「A/B」と、長い順に並べる。分からなければ空。
    前後の発話の声が端に少しかかっただけの人は、数えない。"""
    span = [(a, b) for a, b, _ in seg["w"] if b > a] or [(seg["s"], seg["e"])]
    t, inside = {}, {}
    for k, iv in who.items():
        part = [(sum(max(0, min(b, y) - max(a, x)) for a, b in span), y - x) for x, y in iv]
        t[k] = sum(p for p, _ in part)
        inside[k] = any(p >= n / 2 for p, n in part if p)
    top = max(t.values(), default=0)
    if top < 0.1:
        return ""
    order = sorted(t, key=lambda k: -t[k])
    return "/".join(k for k in order if k == order[0] or t[k] >= max(0.1, top * 0.25) and (inside[k] or t[k] >= top * 0.5))
