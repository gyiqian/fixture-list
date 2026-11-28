#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抓取直播吧（zhibo8）首页赛程，覆盖足球、篮球等常见项目，写入
data/raw/zhibo8/index.html，交给 parse_sources.py 解析。

纯 HTTP 实现：不需要浏览器，可在 GitHub Actions 的 Linux 环境直接运行。

用法：
  python scripts/fetch_zhibo8.py            # 抓首页（默认）
  python scripts/fetch_zhibo8.py --dry-run  # 只打印抓到的场次数量

说明：直播吧首页的赛程是服务端渲染的 <li> 列表，每天滚动更新未来若干天；
      /zhibo/ 赛程页对脚本返回 403，所以从首页取。
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw", "zhibo8")
URLS = [
    "https://www.zhibo8.com/",
    "https://m.zhibo8.cc/",
    "https://m.zhibo8.com/",
]
UA_DESKTOP = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
UA_MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

ITEM_RE = re.compile(
    r'<li[^>]*label="(?P<label>[^"]*)"[^>]*data-time="(?P<dt>[\d\-: ]+)"[^>]*data-type="(?P<type>[^"]+)"[^>]*>'
    r'(?P<body>.*?)</li>', re.S)


def fetch(url, ua, retries=3, timeout=40):
    headers = {
        "User-Agent": ua,
        "Referer": "https://www.zhibo8.cc/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    }
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "ignore")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as e:
            last = e
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError("GET 失败 %s: %s" % (url, last))


def main():
    dry = "--dry-run" in sys.argv
    os.makedirs(RAW, exist_ok=True)

    html, used, errors = "", "", []
    for url in URLS:
        try:
            ua = UA_MOBILE if "m.zhibo8" in url else UA_DESKTOP
            page = fetch(url, ua)
            if ITEM_RE.findall(page):
                html, used = page, url
                break
            errors.append("%s: 页面里没有赛程条目" % url)
        except Exception as e:
            errors.append(str(e))

    items = ITEM_RE.findall(html)
    if not items:
        print("直播吧抓取失败：", file=sys.stderr)
        for e in errors:
            print("  -", e, file=sys.stderr)
        sys.exit(2)

    print("直播吧 %s：%d 场" % (used, len(items)))
    if dry:
        for label, dt, typ, _ in items[:10]:
            print(" -", dt, typ, label)
        return

    with open(os.path.join(RAW, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    with open(os.path.join(RAW, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"fetchedAt": time.strftime("%Y-%m-%d %H:%M"),
                   "sourceUrl": used, "count": len(items)}, f, ensure_ascii=False, indent=1)
    print("OK -> %s" % os.path.join(RAW, "index.html"))


if __name__ == "__main__":
    main()
