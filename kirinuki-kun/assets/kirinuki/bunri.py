"""録画の音から、人の声だけを抜き出して16kHzのwavに書く。kaiseki.py から呼ばれる。
使い方: python bunri.py 録画 出力.wav 部品      (部品: inworld など)

部品は、同じフォルダの nukidashi_名前.py と requirements_名前.txt の2つで1組。ファイルを置けば、settings.json の voice_separation でその名前を選べる。
nukidashi_名前.py には、環境のフォルダ名 FOLDER と、load() を書く。load() は、読み込む音の細かさ、使う装置、「1かたまりの音 → 16kHzの声」の関数を返す。
FOLDER は部品の環境ができる前にも読むので、その環境にしかないものは load() の中で読み込む。"""
import importlib, os, sys, time, wave
from pathlib import Path
import av, numpy as np

OUT_SR = 16000
BLOCK, SIDE = 60, 3        # 一度に処理する秒数と、つなぎ目の前後に付ける余白(秒)


def blocks(path, SR):
    """録画を少しずつ読み、(左の余白, 音)を返す。長い録画でもメモリを使い切らない。"""
    n, side = BLOCK * SR, SIDE * SR
    buf, left = np.zeros((2, 0), "float32"), 0
    with av.open(str(path)) as c:
        rs = av.AudioResampler(format="fltp", layout="stereo", rate=SR)
        def frames():
            for f in c.decode(c.streams.audio[0]):
                f.pts = None
                yield from rs.resample(f)
            yield from rs.resample(None)
        part, size = [], 0
        for f in frames():
            a = f.to_ndarray()
            part.append(a); size += a.shape[1]
            if size < SR * 10:
                continue
            buf = np.concatenate([buf] + part, 1); part, size = [], 0
            while buf.shape[1] >= left + n + side:
                yield left, n, buf[:, :left + n + side]
                keep = left + n - side
                buf, left = buf[:, keep:], side
        buf = np.concatenate([buf] + part, 1)
        while buf.shape[1] > left:
            m = min(n, buf.shape[1] - left)
            yield left, m, buf[:, :left + m + side]
            keep = left + m - side
            if keep <= 0 or m < n:
                break
            buf, left = buf[:, keep:], side


def main():
    src, dst, born = Path(sys.argv[1]), Path(sys.argv[2]), time.time()
    SR, dev, run = importlib.import_module("nukidashi_" + sys.argv[3]).load()
    print(f"  声の抜き出しに使う部品: {sys.argv[3]} / {'グラフィックボード' if dev == 'cuda' else 'CPU'}", flush=True)
    with av.open(str(src)) as c:
        total = (c.duration or 0) / 1e6
    tmp = dst.with_suffix(".part")
    done, t0 = 0, time.time()
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(OUT_SR)
        for left, m, a in blocks(src, SR):
            y = run(a)
            i, j = round(left * OUT_SR / SR), round((left + m) * OUT_SR / SR)
            w.writeframes((y[i:j].clip(-1, 1) * 32767).astype("<i2").tobytes())
            done += m / SR
            el = time.time() - t0
            print(f"\r  声を抜き出しています {min(100, done / max(total, 1) * 100):3.0f}%  残り約{max(1, round(el / done * max(total - done, 0) / 60))}分   ", end="", flush=True)
    print()
    os.replace(tmp, dst)
    # 起動と処理を分けて残す。長い録画の時間を見積もるため
    print(f"起動 {t0 - born:.1f}秒 / 処理 {time.time() - t0:.1f}秒 / 音 {done:.1f}秒", file=sys.stderr)


if __name__ == "__main__":
    main()
