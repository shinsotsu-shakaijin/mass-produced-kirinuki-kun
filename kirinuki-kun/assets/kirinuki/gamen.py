"""録画の画面を数秒おきに縮小し、1分ごとに1枚の一覧画像にまとめる。kaiseki.py から呼ばれる。
左上の数字は録画の先頭からの時刻。録画は読むだけで変更しない。"""
import json, os, shutil

EVERY = 2.0             # 何秒おきに残すか
W, COLS, ROWS = 256, 6, 5   # 縮小後の幅、一覧の列と行(6×5=30枚で1分)


def name(minute):
    return f"{minute // 60}h{minute % 60:02}m.jpg"


def make(path, out, total, say=print):
    """outフォルダに一覧画像を書く。作り終えていれば何もしない。戻り値は一覧の情報。"""
    import av
    from PIL import Image, ImageDraw, ImageFont
    want = {"file": path.name, "bytes": path.stat().st_size, "every": EVERY, "width": W, "cols": COLS, "rows": ROWS}
    mark = out / "一覧.json"
    if mark.exists():
        old = json.loads(mark.read_text(encoding="utf-8"))
        if {k: old.get(k) for k in want} == want:
            say("  前回作った画像を使います。")
            return old
    tmp = out.with_name(out.name + "_作成中")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    font = ImageFont.load_default(size=20)
    sheet, cur, n, shots, shown = None, -1, 0, 0, -1

    def flush():
        if sheet is not None:
            sheet.save(tmp / name(cur), quality=80)

    with av.open(str(path)) as c:
        v = c.streams.video[0]
        start = float(v.start_time * v.time_base) if v.start_time else 0.0
        # 区切りの画面(キーフレーム)が細かい録画は、それだけを読んで速く済ませる
        keys = []
        for p in c.demux(v):
            if p.pts is not None and p.is_keyframe:
                keys.append(float(p.pts * v.time_base))
            if p.pts is not None and float(p.pts * v.time_base) - start > 120:
                break
        gap = max((b - a for a, b in zip(keys, keys[1:])), default=99)
        fast = gap <= EVERY + 0.1
        c.seek(0)
        v.codec_context.skip_frame = "NONKEY" if fast else "DEFAULT"
        v.thread_type = "AUTO"
        h = round(W * v.codec_context.height / v.codec_context.width / 2) * 2
        due = 0.0
        for f in c.decode(v):
            if f.pts is None:
                continue
            t = float(f.pts * v.time_base) - start
            if t < due - 0.05:
                continue
            due = (int((t + 0.05) / EVERY) + 1) * EVERY
            m = int((t + 0.05) // 60)
            if m != cur:
                flush()
                sheet, cur = Image.new("RGB", (W * COLS, h * ROWS)), m
            i = min(int((t + 0.05 - m * 60) / EVERY), COLS * ROWS - 1)
            x, y = i % COLS * W, i // COLS * h
            sheet.paste(f.reformat(width=W, height=h, format="rgb24").to_image(), (x, y))
            t = round(t, 1)
            s = f"{int(t // 3600)}:{int(t // 60) % 60:02}:{t % 60:04.1f}"
            ImageDraw.Draw(sheet).text((x + 4, y + 2), s, font=font, fill="white", stroke_width=2, stroke_fill="black")
            shots += 1
            pct = min(100, int(t / max(total, 1) * 100))
            if pct > shown:
                shown = pct
                print(f"\r  画面を縮小しています {pct:3}%", end="", flush=True)
        flush()
    print()
    if not shots:
        raise RuntimeError("画面を1枚も読めませんでした")
    want["shots"] = shots
    (tmp / "一覧.json").write_text(json.dumps(want, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)
    return want
