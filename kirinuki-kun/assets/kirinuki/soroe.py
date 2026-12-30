"""スマートフォンの動画などを、編集に使える形にそろえた写しを作る。kaiseki.py から呼ばれる。元の動画は変更しない。
そろえるもの: コマの間隔(一定でないと、XMLの切れ目が映像とずれる)と、向き(回転の情報を、画面そのものに反映する)。"""
import os, time
from fractions import Fraction

RATES = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(50), Fraction(60000, 1001), Fraction(60), Fraction(120)]


def reason(v):
    """そろえる必要があれば理由を返す。なければ空。v は kaiseki.probe の video。"""
    why = []
    if v.get("rotation"):
        why.append("向きが回転の情報で記録されている")
    r = v["fps"][0] / v["fps"][1] if v["fps"] else 0
    if min(abs(r - float(x)) for x in RATES) > 0.004 or v.get("uneven", 0) > 0.05:
        why.append("コマの間隔が一定でない")
    return "、".join(why)


def target(v):
    """そろえた後のコマ数(1秒あたり)。一番多い間隔に近い値にする。"""
    r = 1 / v["gap_mid"] if v.get("gap_mid") else 30
    near = min(RATES, key=lambda x: abs(float(x) - r))
    return near if abs(float(near) - r) < 1 else Fraction(60 if r > 31 else 30)


def make(path, v):
    """そろえた写しを、元の動画と同じ場所に「名前_cfr.mp4」として作る。前に作った写しがあれば使う。"""
    import av
    from av.filter import Graph
    dst = path.with_name(path.stem + "_cfr.mp4")
    if dst.exists() and dst.stat().st_mtime >= path.stat().st_mtime:
        print(f"  前に作った {dst.name} を使います。")
        return dst
    tmp, fps = path.with_name(path.stem + "_cfr_作成中.mp4"), target(v)
    turn = {90: "transpose=cclock,", -270: "transpose=cclock,", -90: "transpose=clock,", 270: "transpose=clock,", 180: "hflip,vflip,", -180: "hflip,vflip,"}.get(v.get("rotation", 0), "")
    side = turn.startswith("transpose")
    w, h = (v["height"], v["width"]) if side else (v["width"], v["height"])
    w, h = w // 2 * 2, h // 2 * 2

    def chain(first, spec, last):
        g = Graph()
        nodes = [first(g)]
        for s in filter(None, spec.split(",")):
            name, _, arg = s.partition("=")
            nodes.append(g.add(name, arg) if arg else g.add(name))
        nodes.append(g.add(last))
        g.link_nodes(*nodes).configure()
        return g

    def drain(g):
        while True:
            try:
                yield g.pull()
            except (av.BlockingIOError, av.EOFError):
                return

    t0, shown = time.time(), -1
    try:
        with av.open(str(path)) as c, av.open(str(tmp), "w") as o:
            vi = c.streams.video[0]
            vi.thread_type = "AUTO"
            total = (c.duration or 0) / 1e6
            zero = (c.start_time or 0) / 1e6
            vo = o.add_stream("libx264", rate=fps, options={"crf": "18", "preset": "veryfast"})
            vo.width, vo.height, vo.pix_fmt = w, h, "yuv420p"
            vo.time_base = 1 / fps
            gv, sound = None, {}
            for a in c.streams.audio:
                s = o.add_stream("aac", rate=48000, layout="stereo")
                s.bit_rate = 192000
                sound[a.index] = [None, s]

            def put_v(f):
                f.pict_type = 0
                o.mux(vo.encode(f))

            for p in c.demux(vi, *c.streams.audio):
                for f in p.decode():
                    if p.stream is vi:
                        if gv is None:
                            if getattr(vi.codec_context, "color_trc", None) in (16, 18):
                                print("  注意: HDRの動画です。写しでは、色が薄く見えることがあります。")
                            spec = f"setpts=PTS-{zero}/TB,{turn}scale={w}:{h},fps=fps={fps}:start_time=0,format=yuv420p"
                            gv = chain(lambda g: g.add_buffer(template=vi), spec, "buffersink")
                        gv.push(f)
                        for x in drain(gv):
                            put_v(x)
                        pct = min(100, int(float(f.time - zero) / max(total, 1) * 100))
                        if pct > shown:
                            shown = pct
                            left = (time.time() - t0) / max(pct, 1) * (100 - pct) / 60
                            print(f"\r  写しを作っています {pct:3}%  残り約{max(1, round(left))}分   ", end="", flush=True)
                    else:
                        q = sound[p.stream.index]
                        if q[0] is None:
                            q[0] = chain(lambda g: g.add_abuffer(template=p.stream), f"asetpts=PTS-{zero}/TB,aresample=48000:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo", "abuffersink")
                        q[0].push(f)
                        for x in drain(q[0]):
                            o.mux(q[1].encode(x))
            gv.push(None)
            for x in drain(gv):
                put_v(x)
            o.mux(vo.encode(None))
            for g, s in sound.values():
                if g:
                    g.push(None)
                    for x in drain(g):
                        o.mux(s.encode(x))
                    o.mux(s.encode(None))
        print()
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return dst
