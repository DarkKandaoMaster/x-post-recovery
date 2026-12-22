"""按 ID 从 fxtwitter 的公开接口取还在的帖子，存原始 JSON、图片和可直接出图的 post.json。"""
import argparse, json, re, sys, urllib.error, urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; x-post-recovery)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("post", help="帖子链接或 ID")
    a.add_argument("--out", required=True, help="输出目录，会在里面建 <ID> 子目录")
    o = a.parse_args()
    m = re.search(r"/status/(\d+)", o.post) or re.fullmatch(r"(\d+)", o.post)
    if not m:
        a.error("认不出帖子 ID")
    i = m[1]
    try:
        raw = json.loads(get(f"https://api.fxtwitter.com/status/{i}"))
    except urllib.error.HTTPError as e:
        print(f"{i}：404，已删除或不可见" if e.code == 404 else f"{i}：接口返回 {e.code}")
        return 1
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"{i}：连不上接口（{e}）")
        return 2
    t = raw.get("tweet")
    if not t:
        print(f"{i}：{raw.get('code')} {raw.get('message')}")
        return 1
    out = Path(o.out) / i
    out.mkdir(parents=True, exist_ok=True)
    (out / "raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    def save(url, name):
        try:
            (out / name).write_bytes(get(url))
            return name
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"图片没下载成功：{url}（{e}）")

    def convert(t, prefix=""):
        u = t["author"]
        ext = lambda url: (re.search(r"\.(png|webp|gif)(\?|$)", url) or [0, "jpg"])[1]
        photos = (t.get("media") or {}).get("photos") or []
        names = [save(p["url"], f"{prefix}photo{n}.{ext(p['url'])}") for n, p in enumerate(photos, 1)]
        av = u.get("avatar_url")
        return {"name": u["name"], "username": u["screen_name"],
                "avatar": save(av, f"{prefix}avatar.{ext(av)}") if av else None,
                "verified": bool((u.get("verification") or {}).get("verified")),
                "text": t["text"], "time": t["created_timestamp"], "images": [n for n in names if n],
                "metrics": {k: t.get(k) for k in ("replies", "retweets", "likes", "bookmarks", "views")}}

    post = convert(t)
    if t.get("quote"):
        post["quote"] = convert(t["quote"], "quote_")
    (out / "post.json").write_text(json.dumps(post, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{i}：还在。{post['metrics']}\n已存：{out}")
    return 0


sys.exit(main())
