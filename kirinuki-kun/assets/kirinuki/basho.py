"""録画と結果の置き場所などを、同じフォルダの settings.json から読む。ファイルがなければ、このフォルダの中の「動画」と「結果」を使う。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read():
    p = HERE / "settings.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise SystemExit(f"settings.json の書き方に間違いがあります: {e}\n場所を書くときは、\\ を2つ続けて \\\\ とします。")


SET = read()
_f = SET.get("folders", {})
VIDEO = Path(_f.get("video") or HERE / "動画")
RESULT = Path(_f.get("result") or HERE / "結果")


# 声だけを録ったトラック {名前: 番号}。OBSなどで音を分けて録った動画でだけ使う。{} なら使わない
TRACKS = SET.get("voice_tracks", {"本人": 2, "通話相手": 3})
if not isinstance(TRACKS, dict) or not all(type(n) is int and 1 <= n <= 32 for n in TRACKS.values()) or len(set(TRACKS.values())) < len(TRACKS):
    raise SystemExit('settings.json の voice_tracks は {"本人": 2, "通話相手": 3} のように、名前と、重ならないトラックの番号で書いてください。')
# ゲーム音だけを録ったトラックの番号。声のトラックに混ざったゲーム音を見つけるために使う。0 なら使わない
GAME = SET.get("game_track", 4)
if type(GAME) is not int or not 0 <= GAME <= 32:
    raise SystemExit("settings.json の game_track は、トラックの番号(使わないなら 0)で書いてください。")
# トラックを分けた録画で、声とゲーム音を別々の音声ファイルに書き出すか。編集ソフトで別々の段に並べるために使う
SPLIT = SET.get("split_audio", True)
if type(SPLIT) is not bool:
    raise SystemExit("settings.json の split_audio は true / false のどちらかにしてください。")

# 選べる部品。nukidashi_名前.py を置くと増える
ENGINES = ("none", *sorted(p.stem[len("nukidashi_"):] for p in HERE.glob("nukidashi_*.py")))
ENGINE = SET.get("voice_separation", "none")   # 声の抜き出しに使う部品。none は使わない
if ENGINE not in ENGINES:
    raise SystemExit(f"settings.json の voice_separation は {' / '.join(ENGINES)} のどれかにしてください。ほかの部品を使うときは、nukidashi_名前.py と requirements_名前.txt をこのフォルダに置いてください。")


def result_dir():
    """結果の置き場所を用意する。"""
    try:
        RESULT.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise RuntimeError(f"結果の置き場所を作れません: {RESULT}\nsettings.json の folders.result を直してください。({e})") from e
    return RESULT
MODE = SET.get("transcription", "standard")   # 文字起こしの既定。standard は標準、fast は速い。開始時にも選べる
if MODE not in ("standard", "fast"):
    raise SystemExit("settings.json の transcription は standard / fast のどちらかにしてください。")
