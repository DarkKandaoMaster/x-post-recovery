"""从 Edge / Chrome 的历史记录和标签页会话里找 X 帖子的痕迹。"""
import argparse, json, os, re, shutil, sqlite3, struct, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
STATUS = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([^/?#]+)/status/(\d+)", re.I)
URL_BYTES = re.compile(rb"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/", re.I)


def roots(browser):
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"])
        r = {"edge": base / "Microsoft/Edge/User Data", "chrome": base / "Google/Chrome/User Data"}
    elif sys.platform == "darwin":
        base = home / "Library/Application Support"
        r = {"edge": base / "Microsoft Edge", "chrome": base / "Google/Chrome"}
    else:
        r = {"edge": home / ".config/microsoft-edge", "chrome": home / ".config/google-chrome"}
    return [(k, p) for k, p in r.items() if browser in ("all", k) and p.is_dir()]


def posted(i):
    ms = (int(i) >> 22) + 1288834974657
    return datetime.fromtimestamp(ms / 1000).astimezone().isoformat(timespec="seconds")


def chrome_time(us):
    return (datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=us)).astimezone().isoformat(timespec="seconds")


def read_history(path, tmp, skipped):
    """复制后再读，返回按时间排序的 (时间, 网址, 标题)。"""
    copy = Path(tmp) / "History"
    for suffix in ("", "-wal", "-journal"):
        dst = Path(str(copy) + suffix)
        dst.unlink(missing_ok=True)
        try:
            if Path(str(path) + suffix).exists():
                shutil.copyfile(str(path) + suffix, dst)
        except OSError as e:
            skipped.append(f"{path}{suffix}: {e.strerror}")
            if not suffix:
                return []
    db = sqlite3.connect(copy)
    try:
        return [(chrome_time(t), u, n or "") for t, u, n in db.execute(
            "select v.visit_time,u.url,u.title from visits v join urls u on u.id=v.url order by v.visit_time")]
    except sqlite3.Error as e:
        skipped.append(f"{path}: {e}")
        return []
    finally:
        db.close()


def read_session(data):
    """会话文件里每条导航是：长度+网址(单字节，补齐到 4)+长度+标题(UTF-16LE)。"""
    for m in URL_BYTES.finditer(data):
        i = m.start()
        if i < 4:
            continue
        n = struct.unpack_from("<I", data, i - 4)[0]
        if not 10 < n < 4096 or i + n > len(data):
            continue
        url = data[i:i + n].decode("utf-8", "replace")
        j = i + (n + 3) // 4 * 4
        title = ""
        if j + 4 <= len(data):
            k = struct.unpack_from("<I", data, j)[0]
            if 0 < k < 5000 and j + 4 + 2 * k <= len(data):
                title = data[j + 4:j + 4 + 2 * k].decode("utf-16le", "replace")
        yield url, title


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("post", nargs="?", help="帖子链接或 ID")
    a.add_argument("--keyword", help="记得的一段原文")
    a.add_argument("--user", help="用户名，不带 @")
    a.add_argument("--browser", choices=["all", "edge", "chrome"], default="all")
    a.add_argument("--around", type=int, default=3, help="每次打开前后各列几条 X 访问")
    a.add_argument("--out", help="结果存成 JSON")
    o = a.parse_args()
    if not (o.post or o.keyword or o.user):
        a.error("帖子链接/ID、--keyword、--user 至少给一个")
    want = None
    if o.post:
        m = re.search(r"/status/(\d+)", o.post) or re.fullmatch(r"(\d+)", o.post)
        if not m:
            a.error("认不出帖子 ID")
        want = m[1]
    user = o.user.lstrip("@").lower() if o.user else None

    found, skipped, raw = {}, [], []

    def match(url, title):
        m = STATUS.match(url)
        if not m or (want and m[2] != want) or (user and m[1].lower() != user) or (o.keyword and o.keyword not in title):
            return None
        return found.setdefault(m[2], {"id": m[2], "url": f"https://x.com/{m[1]}/status/{m[2]}",
                                       "posted_at": posted(m[2]), "titles": [], "visits": []})

    def add_title(p, title, source):
        title = re.sub(r"^\(\d+\) ", "", title).strip()   # 去掉未读数
        if re.search(r"\S / (X|Twitter)$", title) and title not in [t["title"] for t in p["titles"]]:
            p["titles"].append({"title": title, "source": source})

    histories = []
    for name, root in roots(o.browser):
        for prof in sorted(p for p in root.iterdir() if p.is_dir()):
            tag = f"{name}/{prof.name}"
            if (prof / "History").is_file():
                with tempfile.TemporaryDirectory() as tmp:
                    rows = [r for r in read_history(prof / "History", tmp, skipped)
                            if re.match(r"https?://([\w-]+\.)?(x|twitter)\.com/", r[1])]
                histories.append((tag, rows))
                for t, u, n in rows:
                    p = match(u, n)
                    if p:
                        add_title(p, n, f"{tag}/History")
            sess = prof / "Sessions"
            for f in sorted(sess.iterdir()) if sess.is_dir() else []:
                try:
                    data = f.read_bytes()
                except OSError as e:
                    skipped.append(f"{f}: {e.strerror}")
                    continue
                parsed = False
                for u, n in read_session(data):
                    p = match(u, n)
                    if p:
                        parsed = True
                        add_title(p, n, f"{tag}/Sessions/{f.name}")
                key = want or o.keyword
                if key and not parsed:
                    enc = [e for e in ("utf-8", "utf-16le") if key.encode(e) in data]
                    if enc:
                        raw.append(f"{f}（{'、'.join(enc)}）")

    for p in found.values():
        for tag, rows in histories:
            for i, (t, u, n) in enumerate(rows):
                m = STATUS.match(u)
                if m and m[2] == p["id"]:
                    near = rows[max(0, i - o.around):i + o.around + 1]
                    p["visits"].append({"time": t, "profile": tag,
                                        "around": [{"time": x, "url": y, "title": z[:60]} for x, y, z in near]})

    res = {"posts": sorted(found.values(), key=lambda p: int(p["id"]), reverse=True),
           "unparsed_hits": raw, "skipped": skipped}
    for p in res["posts"]:
        print(f"\n{p['url']}\n  发布时间：{p['posted_at']}（由 ID 算出）")
        for t in p["titles"]:
            print(f"  标题 [{t['source']}]：{t['title']}")
        if not p["titles"]:
            print("  没有留下正文")
        print(f"  打开过 {len(p['visits'])} 次" + (f"，{p['visits'][0]['time']} 到 {p['visits'][-1]['time']}" if p["visits"] else ""))
    print(f"\n共 {len(res['posts'])} 条")
    for x in raw:
        print("文件里有这段内容，但没解析出对应的导航记录：", x)
    for x in skipped:
        print("读不了，已跳过：", x)
    if o.out:
        Path(o.out).parent.mkdir(parents=True, exist_ok=True)
        Path(o.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已存：", o.out)


main()
