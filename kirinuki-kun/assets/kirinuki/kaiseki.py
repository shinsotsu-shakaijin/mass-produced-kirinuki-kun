"""配信録画の解析: 文字起こし、声の有無、音量、声の高さを1つのファイルにまとめ、画面の縮小画像を作る。
録画は読むだけで変更しない。この道具は、映像、音声、文字起こしを外部に送信しない。"""
import csv, gc, hashlib, importlib, json, os, platform, subprocess, sys, time, traceback, wave
from contextlib import contextmanager
from pathlib import Path
import basho, track

HERE = Path(__file__).resolve().parent
SR = 16000
VAD = 0.35  # 声とみなす基準。低いほど拾いやすい
STEP = 0.1  # 音量を測る間隔(秒)
BLOCK = 1800  # 文字起こしを区切る長さ(秒)。長いほどメモリを使う(1時間で約3GB)


def add_gpu_libs():
    """pipで入れたNVIDIAの部品をWindowsが見つけられるようにする。"""
    if os.name != "nt":
        return
    for base in map(Path, sys.path):
        for sub in ("cublas", "cudnn"):
            d = base / "nvidia" / sub / "bin"
            if d.is_dir():
                os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


def hms(t, sep="."):
    ms = int(round(t * 1000))
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}{sep}{ms%1000:03}"


def make_places():
    """録画と結果の置き場所がなければ作る。録画の置き場所を新しく作ったら True。"""
    basho.result_dir()
    if basho.VIDEO.is_dir():
        return False
    try:
        basho.VIDEO.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise RuntimeError(f"録画の置き場所を作れません: {basho.VIDEO}\nsettings.json の folders.video を直してください。({e})") from e
    return True


def pick_files():
    if len(sys.argv) > 1:
        return [Path(p) for p in sys.argv[1:]]
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    ps = filedialog.askopenfilenames(
        title="解析する録画を選んでください(Ctrlを押しながらで複数選べます)",
        initialdir=str(basho.VIDEO if basho.VIDEO.is_dir() else HERE),
        filetypes=[("動画", "*.mp4 *.mkv *.mov *.flv *.ts *.webm *.m4v"), ("すべて", "*.*")])
    root.destroy()
    return [Path(p) for p in ps]


def pick_mode():
    """文字起こしを「標準」と「速い」のどちらで行うかを、始める前に1回だけ聞く。Enterだけなら設定の値を使う。"""
    if not (sys.stdin and sys.stdin.isatty()) or not gpu():     # NVIDIA以外のPCでは、常に軽いモデルを使うので聞かない
        return basho.MODE
    print("文字起こしの方法を選んでください。")
    print("  1: 標準  時間はかかりますが、発言の区切りの時刻がずれにくい方法です")
    print("  2: 速い  文字起こしの時間が、およそ4分の1になります")
    a = input(f"番号を入力してEnter(何も入れなければ {'2' if basho.MODE == 'fast' else '1'}): ").strip().translate({0xFF11: "1", 0xFF12: "2"})   # 全角の数字も受け付ける
    return {"1": "standard", "2": "fast"}.get(a, basho.MODE)


def keep_awake(on):
    """処理の間だけ、Windowsが自動でスリープしないようにする。設定は変えない。"""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


def gpu():
    """NVIDIAのグラフィックボードの(名前, 世代の番号)。なければ None。"""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,compute_cap", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=30, check=True).stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    if not r:
        return None
    name, _, cap = r[0].partition(",")
    try:
        return name.strip(), float(cap)
    except ValueError:
        return name.strip(), 0.0


def backend(g):
    """声を抜き出す部品の版。RTX 50番台(世代12以上)はCUDA 12.8版、ほかのNVIDIAは12.6版、NVIDIA以外はCPU版。"""
    return "cpu" if not g else "cu128" if g[1] >= 12 else "cu126"


STEPS = ["情報", "写しの作成", "音声の読み込み", "声の抜き出し", "声の測定", "文字起こし", "縮小画像"]


class Clock:
    """工程ごとの所要時間を測り、所要時間.csv に1行ずつ書き足す。"""
    def __init__(self):
        self.sec, self.t0 = {}, time.time()

    @contextmanager
    def step(self, name):
        t = time.time()
        try:
            yield
        finally:
            self.sec[name] = self.sec.get(name, 0) + time.time() - t

    def save(self, path, info, state):
        v, g, total = info.get("video") or {}, gpu(), time.time() - self.t0
        p = HERE / "所要時間.csv"
        row = [time.strftime("%Y-%m-%d %H:%M"), path.name, state, round((info.get("duration") or 0) / 60, 1),
               f"{v['width']}x{v['height']}" if v else "", g[0] if g else "NVIDIAなし"]
        head = ["日時", "録画", "結果", "録画の長さ(分)", "画面の大きさ", "グラフィックボード"] + [s + "(秒)" for s in STEPS] + ["合計(秒)"]
        row += [round(self.sec[s]) if s in self.sec else "" for s in STEPS] + [round(total)]
        try:
            if p.exists() and p.read_text(encoding="utf-8-sig").splitlines()[:1] != [",".join(head)]:
                p.replace(HERE / "所要時間_前の形.csv")      # 前の版とは列が違うので、分けて残す
            new = not p.exists()
            with p.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(head)
                w.writerow(row)
        except OSError:
            print("  所要時間を記録できませんでした(所要時間.csv を開いていたら閉じてください)。解析には影響しません。")
        print("  かかった時間: " + "、".join(f"{s} {self.sec[s] / 60:.1f}分" for s in STEPS if self.sec.get(s, 0) >= 1) + f"(合計 {total / 60:.1f}分)")


def probe(path):
    """後で編集ソフト用のXMLを作るために必要な映像の情報を読む。"""
    import av
    with av.open(str(path)) as c:
        info = {"file": path.name, "bytes": path.stat().st_size,
                "duration": c.duration / 1e6 if c.duration else None,
                "audio": [{"rate": s.codec_context.sample_rate, "channels": s.codec_context.channels,
                           "codec": s.codec_context.name, "start": float(s.start_time * s.time_base) if s.start_time else 0}
                          for s in c.streams.audio]}
        if c.streams.video:
            v = c.streams.video[0]
            pts = []
            for p in c.demux(v):
                if p.pts is not None:
                    pts.append(p.pts)
                if len(pts) >= 6000:
                    break
            pts.sort()
            gaps = [float((b - a) * v.time_base) for a, b in zip(pts, pts[1:])]
            r = v.average_rate or v.guessed_rate
            usual = float(1 / r) if r else 0
            first = next(c.decode(v), None) if c.seek(0) is None else None
            info["video"] = {"width": v.codec_context.width, "height": v.codec_context.height,
                             "codec": v.codec_context.name, "fps": [r.numerator, r.denominator] if r else None,
                             "frames": v.frames, "start": float(v.start_time * v.time_base) if v.start_time else 0,
                             "gap_min": min(gaps, default=0), "gap_max": max(gaps, default=0),
                             "gap_mid": sorted(gaps)[len(gaps) // 2] if gaps else 0,
                             "uneven": round(sum(abs(g - usual) > usual * 0.2 for g in gaps) / len(gaps), 3) if gaps else 0,
                             "rotation": first.rotation if first else 0}
    return info


def levels(audio):
    """0.1秒ごとの音量(全体と声の帯域、dB)。"""
    import numpy as np
    n = int(SR * STEP)
    f = np.fft.rfftfreq(n, 1 / SR)
    voice = (f >= 300) & (f <= 3400)
    win = np.hanning(n).astype("float32")
    full, band = [], []
    for i in range(0, len(audio) // n, 6000):
        x = audio[i * n:min((i + 6000) * n, len(audio) // n * n)].reshape(-1, n)
        full.append(20 * np.log10(np.sqrt((x ** 2).mean(1)) + 1e-6))
        s = np.abs(np.fft.rfft(x * win, axis=1)) ** 2
        band.append(10 * np.log10(s[:, voice].sum(1) / n ** 2 * 2 + 1e-12))
    j = lambda a: [int(round(v)) for v in np.concatenate(a)] if a else []
    return j(full), j(band)


def pitch(audio):
    """0.1秒ごとの声の高さ(Hz、声でなければ0)と、声の張り(1kHz以上の割合、0〜100)。叫びを見分けるために使う。"""
    import numpy as np
    hop, n = int(SR * STEP), 1024
    lo, hi = SR // 1000, SR // 80              # 1000Hz〜80Hzの周期
    win = np.hanning(n).astype("float32")
    wr = np.fft.irfft(np.abs(np.fft.rfft(win, 2 * n)) ** 2)[:hi + 2]
    f = np.fft.rfftfreq(2 * n, 1 / SR)
    m = len(audio) // hop
    x = np.pad(audio[:m * hop], (0, n))
    hz, br = np.zeros(m, int), np.zeros(m, int)
    for i in range(0, m, 4000):
        at = np.arange(i, min(i + 4000, m)) * hop + (hop - n) // 2
        a = x[np.maximum(at, 0)[:, None] + np.arange(n)]
        a = a - a.mean(1, keepdims=True)
        loud = np.sqrt((a ** 2).mean(1)) > 0.006   # 約-44dBより小さい音は測らない
        p = np.abs(np.fft.rfft(a * win, 2 * n, axis=1)) ** 2
        r = np.fft.irfft(p, axis=1)[:, :hi + 2] / wr
        r = r / np.maximum(r[:, :1], 1e-9)
        q = r[:, lo:hi + 1]
        top = (q > r[:, lo - 1:hi]) & (q >= r[:, lo + 1:hi + 2])
        best = np.where(top, q, 0).max(1)
        k = (top & (q >= best[:, None] * 0.88)).argmax(1) + lo   # 1オクターブ低く取り違えないよう、最初の山を採る
        ok = loud & (best > 0.5)
        hz[i:i + len(at)] = np.where(ok, np.round(SR / k), 0)
        br[i:i + len(at)] = np.where(loud, np.round(100 * p[:, f >= 1000].sum(1) / np.maximum(p[:, f >= 80].sum(1), 1e-9)), 0)
    return hz.tolist(), br.tolist()


def engine_part(engine):
    """声の抜き出しの部品(nukidashi_名前.py)を読む。"""
    return importlib.import_module(f"nukidashi_{engine}")


def engine_of(d):
    """その解析で、声の抜き出しに使った部品。書かれていない古い解析は、OLD と書いた部品のものとして扱う。"""
    if d.get("voice_engine") or not d.get("voice_separated"):
        return d.get("voice_engine") or "none"
    return next((e for e in basho.ENGINES[1:] if getattr(engine_part(e), "OLD", False)), "mae")


def previous(result, info, mode, use, game):
    """同じ録画を、今の設定と同じ部品、同じ声のトラックで解析した結果があれば使い回す。違うときは、前の結果を別名で残す。
    「速い」の結果があって「標準」を選んだときも、やり直す。逆のときは、標準の結果をそのまま使う。"""
    try:
        d = json.loads(result.read_text(encoding="utf-8"))
        # 名前を教えて起こした版(names)は、発言が抜けるので使い回さない
        if d.get("names") or d["source"]["bytes"] != info["bytes"] or d["source"]["file"] != info["file"]:
            return None
        fast = d.get("mode") == "fast"
        # 声のトラックに声がなかった録画は、設定の部品で解析してある
        same = d.get("voice_tracks", {}) == use and (not use or d.get("game_track") == game) and (engine_of(d) == "tracks" if use and not d.get("tracks_empty") else engine_of(d) == basho.ENGINE)
        if same and not (fast and mode == "standard"):
            return d
        kept = result.with_name(f"{result.stem}_{engine_of(d)}{'_fast' if fast else ''}.json")
        result.replace(kept)
        print(f"  前回は別の設定で解析しています。前の結果を {kept.name} に残し、解析し直します。")
    except (OSError, ValueError, KeyError):
        pass
    return None


def complete(d):
    """前回の結果に、今の版で測る項目がすべてそろっているか。そろっていれば、重い処理をやり直さない。"""
    return bool(d) and d.get("version", 0) >= 3 and all(k in d for k in ("level_db", "voice_db", "pitch_hz", "bright", "speech", "segments"))


def uv_run(*args):
    """uvを動かす。失敗したら、理由を記録しながら1回だけやり直す。"""
    if subprocess.run(args).returncode == 0:
        return
    print("  うまくいかなかったので、もう一度試します。", flush=True)
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise OSError(f"部品の用意に失敗しました(終了コード {r.returncode})\n{r.stderr[-1500:]}")


def ready(engine):
    """部品の環境を用意し、動かすPythonの場所を返す。"""
    rt, (folder, listing) = HERE / "_runtime", (engine_part(engine).FOLDER, f"requirements_{engine}.txt")
    env_dir, uv = rt / folder, rt / "uv" / ("uv.exe" if os.name == "nt" else "uv")
    py, ok = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python"), env_dir / "ok.txt"
    req = (HERE / listing).read_text(encoding="utf-8")
    be = backend(gpu())
    want = req + f"# {be}\n"
    # 版の記録がない前の道具の環境は、CUDA 12.6版として使い続ける
    have = [want, req] if be == "cu126" else [want]
    if not ok.exists() or ok.read_text(encoding="utf-8") not in have:
        if be == "cpu":
            print("  NVIDIAのグラフィックボードが見つからないので、CPUで処理します(とても遅くなります)。")
        print("  声を抜き出す部品を用意しています(初回だけ。数GBあります)", flush=True)
        uv_run(str(uv), "venv", "--no-config", "--clear", "--managed-python", "--python", "3.12", str(env_dir))
        uv_run(str(uv), "pip", "install", "--no-config", "--python", str(py), "--torch-backend", be, "-r", str(HERE / listing))
        ok.write_text(want, encoding="utf-8")
    return py


def separate(path, engine=None):
    """声だけの音を作る。設定で「使わない」ならNoneを返す。失敗したら、その録画を飛ばす(入力待ちで止まらない)。
    settings.json に "voice_fallback": true と書いた人だけ、元の音のまま続ける。"""
    engine = engine or basho.ENGINE
    if engine == "none":
        print("  設定に従い、声の抜き出しは使いません。ゲームの音や音楽が大きい録画では、文字起こしの質が落ちます(使い方.txt の「声の抜き出し」を参照)。")
        return None
    rt = HERE / "_runtime"
    tag = hashlib.sha1(f"{path}|{path.stat().st_size}|{engine}".encode()).hexdigest()[:12]
    wav = rt / "tmp" / f"voice_{tag}.wav"
    wav.parent.mkdir(parents=True, exist_ok=True)
    if wav.exists():
        print("  前回抜き出した声を使います。")
        return wav
    log = rt / "bunri_log.txt"
    try:
        log.unlink(missing_ok=True)
        py = ready(engine)
        with log.open("w", encoding="utf-8") as f:
            subprocess.run([str(py), str(HERE / "bunri.py"), str(path), str(wav), engine], check=True, stderr=f)
        return wav
    except (subprocess.CalledProcessError, OSError) as e:
        print(f"\n  声を抜き出せませんでした: {e}")
        why = (log.read_text(encoding="utf-8", errors="replace")[-1500:].strip() or "空") if log.exists() else "なし(部品を動かす前に失敗)"
        note(path.name, f"声の抜き出しに失敗(部品: {engine})\n{type(e).__name__}: {e}\n部品の記録(末尾): {why}")
        if not basho.SET.get("voice_fallback"):
            raise RuntimeError("声を抜き出せなかったため、この録画を飛ばしました。") from e
        print("  設定に従い、元の音のまま続けます。ゲームの音が大きい録画では、文字起こしがほとんど失敗します。")
        return None


def read_wav(p):
    import numpy as np
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "int16").astype("float32") / 32768


def load_model(mode="standard"):
    from faster_whisper import WhisperModel
    root = str(HERE / "_runtime" / "models")
    import ctranslate2
    # RTX 50番台は int8 の計算で失敗することがあるので、float16 も試す
    tries = [("large-v3", "cuda", "int8_float16"), ("large-v3", "cuda", "float16"),
             ("large-v3-turbo", "cuda", "int8_float16"), ("large-v3-turbo", "cuda", "float16")] if ctranslate2.get_cuda_device_count() else []
    if mode == "fast":
        tries = [t for t in tries if t[0] == "large-v3-turbo"]
    tries.append(("large-v3-turbo", "cpu", "int8"))
    for name, dev, ct in tries:
        try:
            print(f"  文字起こしの準備: {name} / {'グラフィックボード' if dev == 'cuda' else 'CPU(かなり遅い)'}", flush=True)
            m = WhisperModel(name, device=dev, compute_type=ct, download_root=root)
            import numpy as np
            list(m.transcribe(np.zeros(SR, dtype="float32"), language="ja")[0])  # 部品不足をここで見つける
            return m, f"{name}/{dev}/{ct}"
        except Exception as e:
            print(f"  使えませんでした: {type(e).__name__}: {e}", flush=True)
    raise RuntimeError("文字起こしを開始できませんでした。")


def cut_at(speech, pos, total):
    """posから約BLOCK秒先の、一番長い無言の真ん中を返す。"""
    if total - pos <= BLOCK * 1.2:
        return total
    lo, hi = pos + BLOCK * 0.8, pos + BLOCK * 1.2
    best, at = 0, pos + BLOCK
    for (_, a), (b, _) in zip([[0, pos]] + speech, speech + [[total, total]]):
        x, y = max(a, lo), min(b, hi)
        if y - x > best:
            best, at = y - x, (x + y) / 2
    return at


def transcribe(audio, part, key, speech, mode):
    """途中経過を1文ごとに保存し、中断しても続きから再開する。長い録画は無言の所で区切って処理する。"""
    segs, start, model_name = [], 0.0, None
    if part.exists():
        lines = part.read_text(encoding="utf-8").splitlines()
        rows = []
        for l in lines:
            try:
                rows.append(json.loads(l))
            except ValueError:
                break
        if rows and rows[0].get("key") == key:
            model_name = rows[0].get("model")
            segs = rows[1:]
            start = segs[-1]["e"] if segs else 0.0
            print(f"  前回の続き({hms(start)[:8]})から再開します。")
    total = len(audio) / SR
    if total - start < 0.5:
        return segs, model_name
    model, model_name = load_model(mode)
    with part.open("w", encoding="utf-8") as f:
        for row in [{"key": key, "model": model_name}] + segs:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        t0, shown, first, pos = time.time(), -1, start, start
        while total - pos >= 0.5:
            end = cut_at(speech, pos, total)
            if not any(x < end and y > pos for x, y in speech):
                pos = end
                continue
            it, _ = model.transcribe(
                audio[int(pos * SR):int(end * SR)], language="ja", beam_size=5, word_timestamps=True,
                condition_on_previous_text=False, vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200, "threshold": VAD})
            for s in it:
                row = {"s": round(s.start + pos, 2), "e": round(s.end + pos, 2), "t": s.text.strip(),
                       "lp": round(s.avg_logprob, 2), "ns": round(s.no_speech_prob, 2), "cr": round(s.compression_ratio, 2),
                       "w": [[round(w.start + pos, 2), round(w.end + pos, 2), w.word] for w in (s.words or [])]}
                segs.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                pct = int(row["e"] / total * 100)
                if pct > shown:
                    shown = pct
                    done = max(row["e"] - first, 1)
                    left = (time.time() - t0) / done * (total - row["e"])
                    print(f"\r  {pct:3}%  録画の {hms(row['e'])[:8]} まで完了  残り約{max(1, round(left/60))}分   ", end="", flush=True)
            pos = end
    print()
    return segs, model_name


def listen(path, clock, info, old, out, result, key, mode, use, game):
    """声を抜き出して測り、文字に起こして _解析.json を書く。"""
    print("[2/6] 音声を読み込んでいます(数分かかることがあります)")
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    with clock.step("音声の読み込み"):
        audio = decode_audio(str(path), sampling_rate=SR)
        full, band = levels(audio)
    n_mix, tr = len(audio), None

    def find(x):
        got = get_speech_timestamps(x, VadOptions(threshold=VAD, min_silence_duration_ms=200, speech_pad_ms=50))
        return [[round(y["start"] / SR, 2), round(y["end"] / SR, 2)] for y in got]

    print("[3/6] 声の抜き出し")
    if use:
        print("  声が別のトラックに分かれた録画として読みます。")
        with clock.step("音声の読み込み"):
            tr = track.voices(path, use, n_mix, find, lambda x: levels(x)[0], game)
        if not tr:
            print("  声のトラックに声がないので、1番目のトラックを使います。録画の設定と、settings.json の voice_tracks を確かめてください。")
        elif tr["silent"]:
            print(f"  注意: {'、'.join(tr['silent'])}のトラックには声がありません。話していたのなら、OBSのトラックの割り当てを確かめてください。")
        if tr and track.tell(tr["leak_check"]):
            print(track.tell(tr["leak_check"]))
            print("  その発話は消さずに残し、一覧に印を付けます。")
    wav = None
    if tr:
        print("  声のトラックだけで解析するので、声の抜き出しは省きます。")
    else:
        with clock.step("声の抜き出し"):
            wav = separate(path)
    if tr:
        audio = tr.pop("audio")
        band = levels(audio)[0]
    elif wav:
        del audio
        audio = read_wav(wav)
        if abs(len(audio) - n_mix) > SR:
            print(f"  注意: 抜き出した声の長さが元と{(len(audio) - n_mix) / SR:+.1f}秒違います。")
        band = levels(audio)[0]
    elif old and basho.ENGINE != "none":
        print("  前回の解析結果を残し、上書きしません。")
        return old["segments"], old["audio_seconds"]
    print("[4/6] 声の有無を測っています")
    with clock.step("声の測定"):
        speech = tr["speech"] if tr else find(audio)
        hz, br = pitch(audio)   # 抜き出しなしだと、ゲームや音楽の高さも混ざる
    part = out / f"{path.stem}_途中経過.jsonl"
    if old:
        print("[5/6] 前回の文字起こしを使います(やり直すなら、先に「結果」の_解析.jsonを削除してください)")
        segs, model_name = old["segments"], old["model"]
    else:
        print("[5/6] 声を文字に起こしています(初回は約3GBの準備があります)")
        with clock.step("文字起こし"):
            segs, model_name = transcribe(audio, part, key, speech, mode)
    data = {"version": 3, "voice_separated": bool(wav or tr), "voice_engine": "tracks" if tr else basho.ENGINE if wav else "none", "source": info, "audio_seconds": round(len(audio) / SR, 2), "model": model_name,
            "mode": old.get("mode", "standard") if old else mode,
            "step": STEP, "level_db": full, "voice_db": band, "pitch_hz": hz, "bright": br, "speech": speech, "segments": segs}
    if use:
        data["voice_tracks"], data["game_track"] = use, game
        if tr:
            for s in segs:
                s["who"] = track.speaker(s, tr["voices"])
                s.pop("leak", None)
                if track.leaky(s, tr):
                    s["leak"] = True
            data.update({k: tr[k] for k in ("voices", "silent", "quiet_db", "leaks", "leak_check", "game_db")})
        else:
            data["tracks_empty"] = True
    tmp = result.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(result)
    with (out / f"{path.stem}_字幕.srt").open("w", encoding="utf-8-sig") as f:
        for i, s in enumerate((s for s in segs if s["t"]), 1):
            f.write(f"{i}\n{hms(s['s'], ',')} --> {hms(max(s['e'], s['s'] + 0.3), ',')}\n{s['t']}\n\n")
    part.unlink(missing_ok=True)
    if wav:
        wav.unlink(missing_ok=True)
    return segs, data["audio_seconds"]


def split(path, info, use, game, result):
    """声とゲーム音を別々の音声ファイルに書き出し、その名前を _解析.json に書く。失敗しても解析の結果は残す。"""
    d = json.loads(result.read_text(encoding="utf-8"))
    if d.get("voice_engine") != "tracks" or not info.get("video"):
        return
    rows = []
    if basho.SPLIT:
        try:
            rows = track.split(path, info, use, game)
        except Exception:
            note(path.name, traceback.format_exc())
            print("  声とゲーム音を、別々の音声ファイルにできませんでした。空き容量を確かめてください。解析の結果は使えます。")
    if d.get("stems", []) != rows:
        d["stems"] = rows
        tmp = result.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(result)


def analyze(path, mode):
    """録画1本を解析し、所要時間を記録する。"""
    clock, info, state = Clock(), {}, "失敗"
    try:
        state = work(path, clock, info, mode)
    finally:
        clock.save(path, info, state)


def work(path, clock, info, mode):
    if not path.is_file():
        raise FileNotFoundError(f"ファイルが見つかりません: {path}")
    out = basho.result_dir()
    print(f"録画: {path.name}")
    print("[1/6] 映像の情報を読んでいます")
    with clock.step("情報"):
        info.update(probe(path))
    if not info["audio"]:
        raise RuntimeError("この動画には音声がないため、解析できません。")
    if info.get("video"):
        import soroe
        why = soroe.reason(info["video"])
        if why:
            print(f"  {why}ので、編集に使える写しを作ります。元の動画は変更しません。")
            with clock.step("写しの作成"):
                path = soroe.make(path, info["video"])
                info.clear()
                info.update(probe(path))
            print(f"  これからは {path.name} を使います。編集ソフトでも、この写しを使ってください。")
    key = f"{path.name}|{path.stat().st_size}|2" + ("|fast" if mode == "fast" else "")
    use = track.plan(info)
    game = track.game(info, use)
    if use:
        key += "|" + json.dumps(use, ensure_ascii=False)
    result = out / f"{path.stem}_解析.json"
    old = previous(result, info, mode, use, game)
    if complete(old):
        print("[2/6]〜[5/6] 前回の解析結果をそのまま使います(やり直すなら、先に「結果」の_解析.jsonを削除してください)")
        segs, seconds, state = old["segments"], old["audio_seconds"], "使い回し"
    else:
        segs, seconds = listen(path, clock, info, old, out, result, key, mode, use, game)
        state = "完了(速い)" if mode == "fast" else "完了"
    if use:
        with clock.step("音声の読み込み"):
            split(path, info, use, game, result)
    print("[6/6] 画面の縮小画像を作っています")
    if info.get("video"):
        try:
            import gamen
            with clock.step("縮小画像"):
                gamen.make(path, out / f"{path.stem}_画面", seconds)
        except Exception:
            note(path.name, traceback.format_exc())
            print("\n  縮小画像を作れませんでした。解析結果は保存済みです。「エラー記録.txt」ができたことをチャットで伝えてください。")
    else:
        print("  映像がないので省略します。")
    print(f"\n{path.name}: {len(segs)}件の発話を記録しました。")
    return state


def note(path, text):
    """エラー記録に書き足す。"""
    with (HERE / "エラー記録.txt").open("a", encoding="utf-8") as f:
        f.write(f"[{time.strftime('%Y-%m-%d %H:%M')}] {path} / {platform.platform()} / {gpu() or 'NVIDIAなし'}\n{text}\n")


def main():
    add_gpu_libs()
    if make_places() and len(sys.argv) < 2:
        print(f"準備ができました。録画を入れるフォルダを作りました: {basho.VIDEO}")
        print("ここに録画を入れて、もう一度 start.bat を動かしてください。")
        return
    mode = pick_mode()
    paths = list(dict.fromkeys(p.resolve() for p in pick_files()))
    if not paths:
        print("ファイルが選ばれなかったので終了します。")
        return
    stems = [p.stem.lower() for p in paths]
    if len(set(stems)) < len(stems):
        print("同じ名前の録画があり、結果が上書きされてしまいます。別の名前に変えてから、もう一度選んでください。")
        return
    bad = []
    keep_awake(True)
    try:
        for i, p in enumerate(paths, 1):
            if len(paths) > 1:
                print(f"\n===== {i}本目 / 全{len(paths)}本 =====")
            try:
                analyze(p, mode)
            except Exception as e:
                note(p.name, traceback.format_exc())
                bad.append(p.name)
                print(f"\n  {p.name} は解析できませんでした: {type(e).__name__}: {e}")
            gc.collect()
    finally:
        keep_awake(False)
    print(f"\n完了しました。成功 {len(paths) - len(bad)}本 / 失敗 {len(bad)}本")
    if bad:
        print("失敗した録画: " + "、".join(bad))
        print("「エラー記録.txt」ができたことを、チャットで伝えてください。")
    else:
        print("チャットで「終わった」と伝えてください。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n中断しました。もう一度起動して同じ録画を選ぶと、続きから再開します。")
    except Exception:
        text = traceback.format_exc()
        note("全体", text)
        print("\nエラーで止まりました。「エラー記録.txt」をチャットに渡してください。\n")
        print(text)
