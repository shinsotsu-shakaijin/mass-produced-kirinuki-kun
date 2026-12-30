r"""見所集の全発言の字幕を、編集できるSRTで作る。
使い方: python3 jimaku.py full jimaku.json 出力フォルダ [--settings settings.json]
jimaku.json:
{"xml": "見所集.xml", "analysis": "解析.json"(koe.pyやwarai.pyを通す前のもの), "name": "英数字の名前",
 "folder": "D:\\kirinuki\\動画", "colors": {"A": "#00685C", "B": "#D42A66"},
 "douga": "動画の情報.json"(なくてもよい),
 使った jimaku.json の写しは、出力フォルダに「名前_jimaku.json」として残る。
 (folder を省くと設定の folders.video、colors を省くと、動画の情報にある cast の color を使う。そのとき who は cast の name か call)
 "cues": [{"id": 1, "seg": [152, 153], "text": "1行目\n2行目", "who": "A", "mark": "?", "start": 5030.4, "end": 5031.2}]}
seg は解析の発話番号(最初と最後)。start/end は元録画の時刻で、発話の途中で区切るときだけ書く。cuesは動画に出る順に並べる。
録画が複数なら analysis を ["解析1.json", "解析2.json"](見所集のsourcesと同じ順)にし、cues に "src": 番号(0から、省略時0)を書く。
同じ発話が2か所に使われている場面は扱えない。mark "?" は聞き取れなかった所。
できるのは「名前_full.srt」の1本。声のトラックを分けた録画では、その代わりに、トラックごとの「名前_full_トラックの名前.srt」ができる。
トラックを決められない字幕は「名前_full_不明.srt」に入れて注意を出す。track を書いて作り直せば、なくなる。
どのトラックに入れるかは解析から決まる。変えたい字幕にだけ、cues に "track": "通話相手" のように書く(名前は設定の voice_tracks のもの)。"""
import os, re, sys
from cues import prepare
from settings import take_option
opt = take_option(sys.argv)
if len(sys.argv) != 4 or sys.argv[1] != "full":
    sys.exit("使い方: python3 jimaku.py full jimaku.json 出力フォルダ")
cfgp, OUT = sys.argv[2:4]
J = prepare(cfgp, OUT, opt); Q = J.Q
T, note = J.tracks() if any(d.get("voices") for d in J.D) else ({}, [])
def write(L, tail):
    p = os.path.join(OUT, J.c["name"] + tail + ".srt")
    with open(p, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write("".join(f"{i}\n{J.tc(q['s'])} --> {J.tc(q['e'])}\n{'【?】' if q.get('mark') == '?' else ''}{q['text']}\n\n" for i, q in enumerate(L, 1)))
    print(p, len(L), "枚 / 聞き取れない所", sum(q.get("mark") == "?" for q in L))
if T:
    for k, L in T.items(): write(L, "_full_" + re.sub(r'[\\/:*?"<>|\s]', "_", k))
    for n in note: print("注意:", n)
else:
    J.finish(Q); write(Q, "_full")
