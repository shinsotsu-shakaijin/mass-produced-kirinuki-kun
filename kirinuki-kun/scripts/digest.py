"""解析ファイルを読みやすい一覧にする。
使い方: python3 digest.py 解析.json > 一覧.txt
        python3 digest.py 解析.json --detail 100-120   (発話番号の範囲の正確な声の区間)"""
import sys
from common import load, hms
d = load(sys.argv[1]); S = d["segments"]; SP = d["speech"]; V = d["voice_db"]; st = d["step"]
if "--detail" in sys.argv:
    a, b = map(int, sys.argv[sys.argv.index("--detail") + 1].split("-"))
    for i in range(a, min(b, len(S) - 1) + 1):
        s = S[i]
        print(i, hms(s["s"]), "|", s["t"], "| 終わり", hms(s["e"]), "| 最後の語", hms(s["w"][-1][0]) if s["w"] else "-")
    lo, hi = S[a]["s"] - 8, S[min(b, len(S) - 1)]["e"] + 5
    for k, iv in d.get("voices", {}).items(): print(f"{k}の声:", " ".join(f"{hms(x)}-{hms(y)}" for x, y in iv if y > lo and x < hi))
    print("声の区間:", " ".join(f"{hms(x)}-{hms(y)}" for x, y in SP if y > lo and x < hi))
else:
    v = d["source"].get("video") or {}
    print(f"# {d['source']['file']} 長さ{hms(d['audio_seconds'])} 声{sum(b-a for a,b in SP)/60:.0f}分 発話{len(S)}件 映像{v.get('width')}x{v.get('height')} {v.get('fps')}")
    if d.get("voices"): print("# 話した人は、声のトラックから決めた。A/B は2人の声が混ざる発話。", "声がなかったトラック: " + "、".join(d["silent"]) if d["silent"] else "")
    print("# 番号 時刻 声の最大音量dB 内容")
    for i, s in enumerate(S):
        m = max(V[int(s["s"] / st):int(s["e"] / st) + 1] or [-99])
        print(i, hms(s["s"])[:-2], m, *([f"[{s['who'] or '?'}{' ※ゲーム音かも' if s.get('leak') else ''}]"] if "who" in s else []), s["t"])
