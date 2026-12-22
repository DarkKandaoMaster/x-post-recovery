"""在 Edge / Chrome 的网页渲染进程内存里找某条帖子的互动数据（仅 Windows）。只输出数字和归属。"""
import argparse, ctypes as C, json, re, subprocess, sys
from collections import Counter
from ctypes import wintypes as T
from urllib.parse import unquote

sys.stdout.reconfigure(encoding="utf-8")
METRIC = re.compile(r'"(view_count|favorite_count|reply_count|retweet_count|quote_count|bookmark_count)":(\d+)'
                    r'|"(views)":\{"count":"(\d+)"')
WINDOW = 65536     # 每次命中前后各看这么多字符
CHUNK = 1 << 25
DEC = json.JSONDecoder()


def own_id(o):
    """这个对象自己是哪条帖子；不是帖子返回 None。"""
    if o.get("__typename") == "User" or "screen_name" in o:
        return None
    for k in ("rest_id", "id_str", "id"):
        v = str(o.get(k, ""))
        if re.fullmatch(r"\d{15,20}", v):
            return v


def attribute(text):
    """每个互动数字归到包着它的、最近的那个有自己 ID 的 JSON 对象。"""
    if "%22" in text:
        text = unquote(text, errors="replace")
    braces = [m.start() for m in re.finditer(r"\{", text)]
    cache = {}
    for m in METRIC.finditer(text):
        name, value, owner = m[1] or m[3], int(m[2] or m[4]), None
        for b in reversed([b for b in braces if b < m.start()]):
            if b not in cache:
                try:
                    obj, end = DEC.raw_decode(text, b)
                    cache[b] = (own_id(obj), end)
                except (ValueError, RecursionError):
                    cache[b] = (None, 0)
            i, end = cache[b]
            if i and end >= m.end():
                owner = i
                break
        yield owner, "view_count" if name == "views" else name, value


class MBI(C.Structure):
    _fields_ = [("base", C.c_uint64), ("abase", C.c_uint64), ("aprot", T.DWORD), ("p1", T.DWORD), ("size", C.c_uint64),
                ("state", T.DWORD), ("prot", T.DWORD), ("type", T.DWORD), ("p2", T.DWORD)]


def renderers():
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' or Name='chrome.exe'\" | ?{$_.CommandLine -match "
           "'--type=renderer' -and $_.CommandLine -notmatch '--extension-process'} | %{$_.ProcessId}")
    return [int(x) for x in subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                                           capture_output=True, text=True).stdout.split()]


def scan(k, pid, target, result):
    h = k.OpenProcess(0x0410, False, pid)
    if not h:
        return None
    keys = [(target.encode(e), e, w) for e, w in (("utf-8", 1), ("utf-16le", 2))]
    pad, a, m, hits = WINDOW * 2, 0, MBI(), 0
    while k.VirtualQueryEx(h, a, C.byref(m), C.sizeof(m)):
        # 已提交、私有、可读（排除 NOACCESS 和 GUARD）
        if m.state == 0x1000 and m.type == 0x20000 and not m.prot & 0x101:
            for off in range(0, m.size, CHUNK):
                start = max(0, off - pad)
                buf = C.create_string_buffer(min(m.size, off + CHUNK + pad) - start)
                got = C.c_size_t()
                k.ReadProcessMemory(h, m.base + start, buf, len(buf), C.byref(got))
                data = buf.raw[:got.value]
                for key, enc, w in keys:
                    i, done = data.find(key), -1
                    while i >= 0:
                        hits += 1
                        if i >= done:      # 同一窗口里的后续命中不重复解析
                            s = data[max(0, i - WINDOW * w):i + WINDOW * w].decode(enc, "replace")
                            result.update(set(attribute(s)))
                            done = i + WINDOW * w // 2
                        i = data.find(key, i + len(key))
        a = m.base + m.size
    k.CloseHandle(h)
    return hits


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("id", help="帖子 ID")
    a.add_argument("--json", help="不扫内存，只对这个文本文件做归属判断（测试用）")
    o = a.parse_args()
    if not re.fullmatch(r"\d{15,20}", o.id):
        a.error("ID 应为 15 到 20 位数字")
    result = Counter()
    if o.json:
        result.update(set(attribute(open(o.json, encoding="utf-8").read())))
    else:
        if sys.platform != "win32":
            sys.exit("只支持 Windows")
        k = C.WinDLL("kernel32")
        k.OpenProcess.restype = T.HANDLE
        k.CloseHandle.argtypes = [T.HANDLE]
        k.VirtualQueryEx.argtypes = [T.HANDLE, C.c_uint64, C.POINTER(MBI), C.c_size_t]
        k.VirtualQueryEx.restype = C.c_size_t
        k.ReadProcessMemory.argtypes = [T.HANDLE, C.c_uint64, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
        pids = renderers()
        print(f"渲染进程 {len(pids)} 个")
        for p in pids:
            n = scan(k, p, o.id, result)
            if n is None:
                print(f"  {p}：打不开，跳过")
            elif n:
                print(f"  {p}：ID 出现 {n} 次")
    groups = {"属于目标": lambda i: i == o.id, "属于别的推文": lambda i: i and i != o.id, "归属不明": lambda i: not i}
    for title, ok in groups.items():
        rows = sorted((i or "", n, v) for i, n, v in result if ok(i))
        print(f"\n{title}：" + ("" if rows else "无"))
        for i, n, v in rows:
            print(f"  {i + '  ' if i and i != o.id else ''}{n} = {v}")


if __name__ == "__main__":
    main()
