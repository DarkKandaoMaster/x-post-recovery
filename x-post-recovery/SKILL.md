---
name: x-post-recovery
description: 找回用户自己删掉的 X（Twitter）帖子：从本机 Edge / Chrome 的历史记录、标签页会话和网页内存里找原文、链接、发布时间、互动数据，再按 X 的版式重画成截图。凡是用户说"我把推文/帖子删了，还能找回来吗""删之前忘了截图""帮我还原这条推文的页面""删掉的那条浏览量是多少"，或者想把一条 X 帖子画成截图时，都应使用本技能。
---

# 找回删掉的 X 帖子

用来找回用户自己的帖子。本技能目录记作 `<skill>`，输出目录记作 `<out>`，放在用户的工作目录里，不要放进本技能目录。

**尽早做，先别关浏览器。** 标签页会话只保留最近几份，会被新的覆盖；网页内存在标签页关闭或刷新后就没了。

需要 Python 3.9+，只有出图要装 `playwright` 包（用本机 Edge / Chrome，不用 `playwright install`）。

## 流程

### 1. 找 ID 和原文

```bash
python <skill>/scripts/find_trace.py <链接或ID> --out <out>/trace.json
python <skill>/scripts/find_trace.py --keyword "记得的一段原文"
python <skill>/scripts/find_trace.py --user <用户名>
```

条件可以叠加，`--browser edge|chrome` 限定浏览器。

- 原文在页面标题里，格式是"X 上的 昵称：“正文” / X"。标题没有换行，链接是 t.co 短链；用户手上有原文时以用户的为准，标题用来核对。
- X 是单页应用，切页面时标题会慢一拍，同一个网址下可能混进别的帖子的标题。出现几个不同正文时，对照各自的 ID、时间和用户的记忆分辨。
- 历史记录里的标题在删帖后再打开时会变成"X"，这时看 `Sessions` 来源的标题。
- 只记得大概时间时，用 `--user` 列出全部，按发布时间挑。删掉的帖子用第 2 步查会得到 404。
- 发布时间由 ID 算出，精确到秒。
- 标题末尾有 t.co 链接，通常表示带图或视频；没有就多半没有。
- `trace.json` 的 `visits` 里有每次打开前后的访问，可以用来推断它引用了哪条、有哪些跟帖。
- `trace.json` 含浏览记录，提醒用户别提交进 git。

### 2. 取还在的公开资料

```bash
python <skill>/scripts/fetch_public.py <ID> --out <out>
```

对目标 ID 跑一次确认已删，再对用户另一条还在的帖子跑，拿到昵称、头像、认证状态。跟帖和被引用的帖子也这样取。结果在 `<out>/<ID>/`，其中 `post.json` 可以直接出图，也可以当模板改。

接口连不上时，用无头 Edge / Chrome 打开 `https://platform.twitter.com/embed/Tweet.html?id=<ID>`，截取页面发出的 `tweet-result` 响应，里面有正文、昵称、头像、图片地址和点赞数；已删的帖子返回 `TweetTombstone`。

### 3. 找互动数据（仅 Windows，可选）

```bash
python <skill>/scripts/scan_memory.py <ID>
```

用户问浏览量、点赞数时才跑。它只读网页渲染进程，只搜这个 ID，只打印数字和归属。

- 只有"属于目标"的数字能用。
- "属于别的推文"多半是跟帖：跟帖的数据里也带着目标 ID，很容易认错。
- "归属不明"的不能当结果，也不要拿来猜。
- 都没有就如实说没找到。还可以让用户在看过这条帖子的手机上，先开飞行模式再打开 X App，看有没有旧缓存。

### 4. 出图

写 `<out>/post.json`，图片路径相对它所在目录：

```json
{
  "name": "昵称",
  "username": "用户名",
  "avatar": "avatar.jpg",
  "verified": true,
  "text": "正文，保留换行。https://example.com/a/long/path",
  "time": "2026-01-01T09:30:00+08:00",
  "links": {"https://example.com/a/long/path": "example.com/a/long…"},
  "images": ["photo1.jpg"],
  "metrics": {"replies": 1, "retweets": 2, "likes": 3, "bookmarks": 4, "views": 500},
  "quote": {"name": "", "username": "", "avatar": "", "verified": false, "text": "", "time": ""}
}
```

必填 `name`、`username`、`text`。`links` 不写时按 X 的习惯自动缩短；`time` 也可以写 Unix 秒。

```bash
python <skill>/scripts/render_post.py <out>/post.json --out <out>/还原.png
python <skill>/scripts/render_post.py <out>/post.json --out <out>/还原_深色.png --theme dark
```

出图后打开看一遍，逐字核对正文。

## 判断规则

- 没查到的数据留空，不编。
- 推断出来的内容（比如引用卡片）单独出一版，说明依据，让用户选；确定的那版不带。
- 告诉用户截图是重画的，不是原页面，图标和间距会有细微差别。

## 走不通的路（2026-12-22 实测）

| 做法 | 结果 |
|---|---|
| 直接请求 `cdn.syndication.twimg.com/tweet-result` | 对还在的帖子也返回 403，要通过上面的嵌入页取 |
| 无头浏览器直接打开 x.com | 被拒绝，不要硬绕，用本地模板重画 |
| 搜 Edge 的磁盘缓存、IndexedDB、Service Worker 缓存 | 没搜到帖子数据；`Cache_Data` 的 `index`、`data_*` 当时被浏览器占用，没读到 |
