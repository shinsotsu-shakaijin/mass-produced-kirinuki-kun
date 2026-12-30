"""人ごとの設定(settings.json)を読む。設定がなくても、既定の値で動く。
使い方: python3 settings.py [settings.json [動画の情報.json]]      中身を確かめて表示する
settings.json はどの動画でも使い回す。動画ごとに変わるもの(PER_VIDEO)は「動画の情報」(例: talk_001_douga.json)に書く。
いつも同じ人が出るなら、settings.json にも書ける。両方にあれば、動画の情報を使う。
探す順: 引数の --settings、作業ファイル(scenes.json など)と同じ場所、このスクリプトの1つ上のフォルダ。"""
import os, re, sys
from common import load
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = {
    "folders": {"tool": "", "video": "", "result": ""},   # 道具、録画、結果の置き場所(利用者のPCの場所)
    "length_minutes": {"target": 10, "max": 30},
    "types": {
        "story": {"label": "物語・一人語り", "before_seconds": [1, 3], "lead": 1.0},
        "battle": {"label": "対戦・アクション", "before_seconds": [4, 8], "lead": 4.0},
        "talk": {"label": "企画・掛け合い", "before_seconds": [1, 2], "lead": 0.5}},
    "about": "",                       # ここから respect までは、動画の情報に書く。どんな動画か。AIが文字起こしの間違いに気付く手掛かりにする
    "cast": [],
    "words": [],                       # よく使う言葉。{"word": 正しい表記, "misheard": [間違える表記], "note": 意味}
    "teasable": [], "respect": [],     # いじってよい人("全員" も可)と、下げないもの。動画ごとの指定は依頼文が優先
    "addons": [],                      # addons フォルダに足した部品の名前。なければ空
    "transcription": "standard",       # 文字起こしの既定(PC側の道具が使う)。standard は標準、fast は速い
    "voice_separation": "none",        # 声の抜き出しに使う部品(PC側の道具が使う)。none は使わない
    "voice_tracks": {"本人": 2, "通話相手": 3},   # 声だけを録ったトラック(PC側の道具が使う)。{} なら使わない
    "game_track": 4,                   # ゲーム音だけを録ったトラック(PC側の道具が使う)。0 なら使わない
    "split_audio": True,               # トラックを分けた録画で、声とゲーム音を編集ソフトの別々の段に並べるか
    "voice_fallback": False}           # 声を抜き出せないとき、元の音のまま解析を続けるか(PC側の道具が使う)

PER_VIDEO = ("about", "cast", "words", "teasable", "respect")


def check(s):
    """間違いを文の一覧で返す。空なら問題なし。"""
    bad = [f"知らない項目: {k}" for k in s if k not in DEFAULT and k != "gpu"]
    L = s["length_minutes"]
    if not all(isinstance(L.get(k), (int, float)) for k in ("target", "max")) or not 0 < L["target"] <= L["max"]:
        bad.append("length_minutes は 0 < target <= max の数にする")
    for k, t in s["types"].items():
        if not isinstance(t.get("lead"), (int, float)) or t["lead"] < 0: bad.append(f"types.{k}.lead を0以上の数にする")
    for i, c in enumerate(s["cast"], 1):
        if not c.get("name"): bad.append(f"cast の{i}人目に name がない")
        if c.get("color") and not re.fullmatch(r"#[0-9A-Fa-f]{6}", c["color"]): bad.append(f"{c.get('name')} の color は #RRGGBB にする")
    for i, w in enumerate(s["words"], 1):
        if not isinstance(w, dict) or not w.get("word"): bad.append(f"words の{i}番目に word がない")
        elif not isinstance(w.get("misheard", []), list): bad.append(f"words の {w['word']} の misheard は [ ] で囲む")
    names = {c.get("name") for c in s["cast"]}
    bad += [f"teasable の {n} が cast にいない" for n in s["teasable"] if n != "全員" and n not in names]
    bad += [f"追加機能 {a} のフォルダがない(addons/{a} に置くか、設定の addons から外す)" for a in s["addons"] if not os.path.isfile(os.path.join(HERE, "addons", str(a), "guide.md"))]
    if s["transcription"] not in ("standard", "fast"):
        bad.append("transcription は standard / fast のどちらかにする")
    if not re.fullmatch(r"[a-z0-9_]+", str(s["voice_separation"])):
        bad.append("voice_separation は none / inworld のどちらか、または足した部品の名前にする")
    T = s["voice_tracks"]
    if not isinstance(T, dict) or not all(type(n) is int and 1 <= n <= 32 for n in T.values()) or len(set(T.values())) < len(T):
        bad.append("voice_tracks は 名前: トラックの番号 で書き、番号を重ねない")
    if type(s["game_track"]) is not int or not 0 <= s["game_track"] <= 32:
        bad.append("game_track はトラックの番号(使わないなら 0)にする")
    if type(s["split_audio"]) is not bool: bad.append("split_audio は true / false のどちらかにする")
    return bad


def settings(work=None, path=None, douga=None):
    """設定を読み、足りない項目を既定の値で補う。work は作業ファイルの場所、douga は動画の情報。"""
    places = [path] if path else [os.path.join(d, "settings.json") for d in (work and os.path.dirname(os.path.abspath(work)), HERE) if d]
    p = next((q for q in places if os.path.exists(q)), None)
    if path and not p: sys.exit(f"設定が見つからない: {path}")
    u = load(p) if p else {}
    if douga:
        if not os.path.exists(douga): sys.exit(f"動画の情報が見つからない: {douga}")
        v = load(douga); other = [k for k in v if k not in PER_VIDEO]
        if other: sys.exit(f"動画の情報({douga})に書けるのは {' / '.join(PER_VIDEO)} だけ。設定に書くもの: {'、'.join(other)}")
        if "cast" in v and "teasable" not in v:     # いつもの設定から引き継ぐときは、この動画に出ない人を外す
            u["teasable"] = [n for n in u.get("teasable", []) if n == "全員" or n in {c.get("name") for c in v["cast"]}]
        u.update(v)
    s = {k: {**v, **u.get(k, {})} if isinstance(v, dict) else u.get(k, v) for k, v in DEFAULT.items()}
    s["voice_tracks"] = u.get("voice_tracks", DEFAULT["voice_tracks"])     # 書いた人は、書いたとおりに使う
    s["types"] = {k: {**DEFAULT["types"].get(k, {}), **t} for k, t in s["types"].items()}
    s.update({k: v for k, v in u.items() if k not in s})
    bad = check(s)
    if bad: sys.exit(f"設定を直す({p}{'、' + douga if douga else ''}):\n" + "\n".join("・" + b for b in bad))
    s["_path"] = p
    return s


def take_option(argv):
    """argv から --settings の値を抜き取る。"""
    if "--settings" not in argv: return None
    i = argv.index("--settings"); v = argv[i + 1]; del argv[i:i + 2]
    return v


if __name__ == "__main__":
    dg = sys.argv[2] if len(sys.argv) > 2 else None
    s = settings(path=sys.argv[1] if len(sys.argv) > 1 else None, douga=dg)
    print("設定:", s["_path"] or "なし(既定の値)")
    for k, v in (("道具", "tool"), ("録画", "video"), ("結果", "result")): print(f"{k}の場所:", s["folders"][v] or "未設定")
    print(f"長さ: 基本{s['length_minutes']['target']}分、上限{s['length_minutes']['max']}分")
    for k, t in s["types"].items(): print(f"型 {k}: {t.get('label', k)} lead {t['lead']}")
    print("文字起こし:", {"standard": "標準", "fast": "速い"}[s["transcription"]])
    print("声の抜き出し:", {"none": "使わない", "inworld": "inworld"}.get(s["voice_separation"], s["voice_separation"] + "(PC側に、この名前の部品を足した人だけが使える)"))
    print("声のトラック:", "、".join(f"{n}番 {k}" for k, n in s["voice_tracks"].items()) or "使わない", "(トラックが1本の動画には影響しない)")
    if s["addons"]: print("追加機能:", "、".join(s["addons"]))
    if dg or any(s[k] for k in PER_VIDEO):
        print("動画の情報:", dg or "設定に書かれたもの")
        for c in s["cast"]: print("出演者:", c["name"], "/ 呼び名", c.get("call", "-"), "/ いじってよい" if {c["name"], "全員"} & set(s["teasable"]) else "/ いじらない")
        print("動画の内容:", s["about"] or "未記入")
        print("よく使う言葉:", "、".join(w["word"] + (f"(間違い: {'、'.join(w['misheard'])})" if w.get("misheard") else "") for w in s["words"]) or "未記入")
        print("下げないもの:", "、".join(s["respect"]) or "指定なし")
