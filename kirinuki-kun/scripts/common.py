import json, os
def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)
def moved(p, old, new):
    """old フォルダから見た場所 p を、new フォルダから見た場所に直す。ドライブが違えば絶対パスにする。"""
    q = os.path.abspath(os.path.join(old, p))
    try:
        return os.path.relpath(q, new).replace(os.sep, "/")
    except ValueError:
        return q
def save(p, d):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
def hms(t):
    return f"{int(t//3600)}:{int(t//60)%60:02}:{t%60:04.1f}"
def sec(x):
    """'1:02:03.4' / '62:03.4' / 数値 -> 秒"""
    if isinstance(x, (int, float)):
        return float(x)
    t = 0.0
    for p in str(x).split(":"):
        t = t * 60 + float(p)
    return t
