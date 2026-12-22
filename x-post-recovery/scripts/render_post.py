"""按 X 的版式把 post.json 画成 PNG。字段说明见 SKILL.md。"""
import argparse, base64, html, json, mimetypes, re, sys
from datetime import datetime
from pathlib import Path
from playwright.sync_api import Error, sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BADGE = '<svg class="v" viewBox="0 0 22 22"><path fill="#1d9bf0" d="M20.396 11c-.018-.646-.215-1.275-.57-1.816-.354-.54-.852-.972-1.438-1.246.223-.607.27-1.264.14-1.897-.131-.634-.437-1.218-.882-1.687-.47-.445-1.053-.75-1.687-.882-.633-.13-1.29-.083-1.897.14-.273-.587-.704-1.086-1.245-1.44S11.647 1.62 11 1.604c-.646.017-1.273.213-1.813.568s-.969.854-1.24 1.44c-.608-.223-1.267-.272-1.902-.14-.635.13-1.22.436-1.69.882-.445.47-.749 1.055-.878 1.688-.13.633-.08 1.29.144 1.896-.587.274-1.087.705-1.443 1.245-.356.54-.555 1.17-.574 1.817.02.647.218 1.276.574 1.817.356.54.856.972 1.443 1.245-.224.606-.274 1.263-.144 1.896.13.634.433 1.218.877 1.688.47.443 1.054.747 1.687.878.633.132 1.29.084 1.897-.136.274.586.705 1.084 1.246 1.439.54.354 1.17.551 1.816.569.647-.016 1.276-.213 1.817-.567s.972-.854 1.245-1.44c.604.239 1.266.296 1.903.164.636-.132 1.22-.447 1.68-.907.46-.46.776-1.044.908-1.681s.075-1.299-.165-1.903c.586-.274 1.084-.705 1.439-1.246.354-.54.551-1.17.569-1.816zM9.662 14.85l-3.429-3.428 1.293-1.302 2.072 2.072 4.4-4.794 1.347 1.246z"/></svg>'
ICONS = [("replies", "M10 3.5h4a7 7 0 0 1 0 14h-1.5L7 21v-3.9A7 7 0 0 1 10 3.5z"),
         ("retweets", "M4 8.5 7 5.5l3 3M7 6v10a2 2 0 0 0 2 2h4M20 15.5l-3 3-3-3M17 18V8a2 2 0 0 0-2-2h-4"),
         ("likes", "M12 20.5C6 16.5 3 13 3 9.2A4.7 4.7 0 0 1 12 7a4.7 4.7 0 0 1 9 2.2c0 3.8-3 7.3-9 11.3z"),
         ("bookmarks", "M6 3.5h12v17l-6-4.5-6 4.5z"),
         (None, "M12 15V3.5M7.5 8 12 3.5 16.5 8M4 14v5.5h16V14")]
THEMES = {"light": ("#fff", "#0f1419", "#536471", "#eff3f4", "#cfd9de"),
          "dark": ("#000", "#e7e9ea", "#71767b", "#2f3336", "#2f3336")}
CSS = """*{box-sizing:border-box}body{margin:0;background:BG;color:FG;font-family:"Segoe UI",-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
#p{width:600px;border:1px solid LINE;border-width:0 1px;padding-bottom:12px}
.top{height:53px;display:flex;align-items:center;padding:0 16px;font-size:20px;font-weight:700;gap:32px}.top svg{width:20px;fill:FG}
.m{padding:12px 16px 0}.h{display:flex;gap:12px;align-items:center;font-size:15px;line-height:20px}.av{border-radius:50%;background:LINE;object-fit:cover;flex:none}
.g{color:GRAY}.v{width:18px;height:18px;margin-left:2px;vertical-align:-4px;flex:none}.d{margin-left:auto;color:GRAY;font-size:18px;align-self:flex-start;letter-spacing:1px}
.x{white-space:pre-wrap;font-size:17px;line-height:24px;margin-top:12px;overflow-wrap:anywhere}a{color:#1d9bf0}
.im{display:grid;gap:2px;margin-top:12px;border:1px solid CARD;border-radius:16px;overflow:hidden}.im img{width:100%;height:100%;object-fit:cover;display:block}.im.n{grid-template-columns:1fr 1fr}.im.n img{height:250px}
.q{border:1px solid CARD;border-radius:16px;margin-top:12px;padding:12px;font-size:15px;line-height:20px}.qh{display:flex;align-items:center;gap:4px}.qh .v{margin:0}.q .x{font-size:15px;line-height:20px;margin-top:4px}.q a{color:inherit}
.t{font-size:15px;line-height:20px;padding:16px 0}.t b{color:FG}.b{display:flex;justify-content:space-between;border:1px solid LINE;border-width:1px 0;padding:12px 4px;color:GRAY;font-size:13px}.b span{display:flex;align-items:center;gap:4px}.b svg{width:22px;height:22px}"""


def image(base, name):
    p = base / name
    return f"data:{mimetypes.guess_type(p.name)[0] or 'image/jpeg'};base64,{base64.b64encode(p.read_bytes()).decode()}"


def short(url):
    host, _, path = re.sub(r"^https?://(www\.)?", "", url).partition("/")
    path = "/" + path if path else ""
    return host + (path if len(path) <= 15 else path[:15] + "…")


def rich(text, links):
    """先切出链接再转义；links 可指定某个网址显示成什么。"""
    out = []
    for part in re.split(r"(https?://[^\s，。；！？、（）]+|(?<![\w/])[@#]\w+)", text):
        if re.match(r"https?://", part):
            out.append(f"<a>{html.escape(links.get(part) or short(part))}</a>")
        elif re.fullmatch(r"[@#]\w+", part):
            out.append(f"<a>{html.escape(part)}</a>")
        else:
            out.append(html.escape(part))
    return "".join(out)


def when(t):
    """数字当 Unix 秒，ISO 字符串按其时区换到本地，别的字符串原样显示。"""
    if isinstance(t, (int, float)):
        return datetime.fromtimestamp(t)
    try:
        return datetime.fromisoformat(t).astimezone()
    except ValueError:
        return t


def count(n):
    n = int(n)
    return f"{n / 10000:.1f}".rstrip("0").rstrip(".") + "万" if n >= 10000 else f"{n:,}"


def avatar(base, p, size):
    src = f'src="{image(base, p["avatar"])}"' if p.get("avatar") else 'src="data:image/gif;base64,R0lGODlhAQABAAAAACw="'
    return f'<img class="av" style="width:{size}px;height:{size}px" {src}>'


def images(base, p):
    im = p.get("images") or []
    return f'<div class="im{" n" if len(im) > 1 else ""}">' + "".join(f'<img src="{image(base, n)}">' for n in im) + "</div>" if im else ""


def page(p, base, theme):
    css = CSS
    for k, v in zip(("BG", "FG", "GRAY", "LINE", "CARD"), THEMES[theme]):
        css = css.replace(k, v)
    e, m = html.escape, {k: v for k, v in (p.get("metrics") or {}).items() if v is not None}
    badge = BADGE if p.get("verified") else ""
    quote = ""
    if p.get("quote"):
        q = p["quote"]
        d = when(q.get("time") or "")
        d = f"{d.month}月{d.day}日" if isinstance(d, datetime) else e(d)
        quote = (f'<div class="q"><div class="qh">{avatar(base, q, 20)}<b>{e(q["name"])}</b>{BADGE if q.get("verified") else ""}'
                 f'<span class="g">@{e(q["username"])}{" · " + d if d else ""}</span></div>'
                 f'<div class="x">{rich(q["text"], q.get("links") or {})}</div>{images(base, q)}</div>')
    t = when(p.get("time") or "")
    if isinstance(t, datetime):
        t = f"{'上午' if t.hour < 12 else '下午'}{t.hour % 12 or 12}:{t.minute:02d} · {t.year}年{t.month}月{t.day}日"
    t = e(t) + (f" · <b>{count(m['views'])}</b> 查看" if "views" in m else "")
    bar = "".join(f'<span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
                  f'stroke-linejoin="round"><path d="{d}"/></svg>{count(m[k]) if m.get(k) else ""}</span>' for k, d in ICONS)
    return f"""<!doctype html><meta charset="utf-8"><style>{css}</style><div id="p">
<div class="top"><svg viewBox="0 0 24 24"><path d="M7.414 13l5.043 5.04-1.414 1.42L3.586 12l7.457-7.46 1.414 1.42L7.414 11H21v2H7.414z"/></svg>帖子</div>
<div class="m"><div class="h">{avatar(base, p, 40)}<div><b>{e(p["name"])}</b>{badge}<br><span class="g">@{e(p["username"])}</span></div><div class="d">•••</div></div>
<div class="x">{rich(p["text"], p.get("links") or {})}</div>{images(base, p)}{quote}<div class="t g">{t}</div><div class="b">{bar}</div></div></div>"""


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("post", help="post.json，里面的图片路径相对它所在目录")
    a.add_argument("--out", required=True, help="输出 PNG")
    a.add_argument("--theme", choices=THEMES, default="light")
    o = a.parse_args()
    src = Path(o.post)
    doc = page(json.loads(src.read_text(encoding="utf-8")), src.parent, o.theme)
    Path(o.out).parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        for channel in ("msedge", "chrome"):
            try:
                b = pw.chromium.launch(channel=channel, headless=True)
                break
            except Error:
                continue
        else:
            sys.exit("没找到能用的 Edge 或 Chrome")
        g = b.new_page(viewport={"width": 600, "height": 900}, device_scale_factor=2)
        g.set_content(doc)
        g.locator("#p").screenshot(path=o.out)
        b.close()
    print("已存：", o.out)


main()
