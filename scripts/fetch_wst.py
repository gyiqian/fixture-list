#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抓取 WPBSA 中文站（wpbsacn.com）的斯诺克赛程，写入 data/raw/wst-html/<slug>.html。

纯 HTTP 实现：不需要浏览器，可在 GitHub Actions 的 Linux 环境直接运行。

覆盖两类赛事：
  1. 列表页里「进行中 / 即将开始」且带详情链接的赛事；
  2. 列表页内嵌 groupedTournamentsData 里、尚未给链接但已排定开赛日期的赛事
     （用其中的 id 直接拼详情页；只有已发布场次的页面才会被保存）。

用法：
  python scripts/fetch_wst.py            # 抓近期赛事
  python scripts/fetch_wst.py --dry-run  # 只列出将要抓取的赛事
  python scripts/fetch_wst.py --all      # 连同已结束的赛事一起抓
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw", "wst-html")
LIST_URL = "https://wpbsacn.com/home/tournaments/"
DETAIL_URL = "https://wpbsacn.com/tournament-details/?id="

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BJT = timezone(timedelta(hours=8))


def get(url, referer=None, retries=3, timeout=40):
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    }
    if referer:
        headers["Referer"] = referer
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


def _dates(block):
    m = re.findall(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*-\s*(\d{4})年(\d{1,2})月(\d{1,2})日", block)
    if not m:
        return None
    d = m[0]
    return ("%s-%02d-%02d" % (d[0], int(d[1]), int(d[2])),
            "%s-%02d-%02d" % (d[3], int(d[4]), int(d[5])))


def parse_list(html):
    """列表页卡片：带“查看详情”链接的赛事。"""
    items = []
    for block in re.split(r'<div class="tournament-item">', html)[1:]:
        block = block.split('<div class="tournament-item">')[0]
        url_m = re.search(r'href="(/tournament-details/\?id=[0-9a-f-]+)"', block)
        name_m = re.search(r'<h3[^>]*>(.*?)</h3>', block, re.S)
        dates = _dates(block)
        if not (url_m and name_m and dates):
            continue
        place_m = re.search(r'tournament-location[^>]*>.*?</i>\s*([^<]+)', block, re.S)
        status = "待开始"
        if "status-completed" in block or "已结束" in block[:400]:
            status = "已结束"
        elif "status-ongoing" in block or "进行中" in block[:400]:
            status = "进行中"
        items.append({
            "name": re.sub(r"<[^>]+>", "", name_m.group(1)).strip(),
            "start": dates[0], "end": dates[1],
            "place": place_m.group(1).strip() if place_m else "",
            "detailUrl": "https://wpbsacn.com" + url_m.group(1),
            "status": status,
        })
    return items


def parse_grouped(html):
    """列表页内嵌 JSON：还没给链接、但已排定日期的赛事。"""
    m = re.search(r"var groupedTournamentsData\s*=\s*(\{.*?\});", html, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except Exception:
        return []
    out = []
    for block in data.values():
        for t in block.get("tournaments", []):
            start, end = t.get("start_date"), t.get("end_date")
            tid = t.get("id")
            if not (start and tid):
                continue
            out.append({
                "name": t.get("name_cn") or t.get("name") or tid,
                "start": start, "end": end or start,
                "place": "",
                "detailUrl": DETAIL_URL + tid,
                "status": "待开始",
            })
    return out


def slug(name, url):
    hexid = url.rsplit("=", 1)[-1][:8]
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "-", name)[:40] + "-" + hexid


def main():
    dry = "--dry-run" in sys.argv
    include_done = "--all" in sys.argv or dry
    os.makedirs(RAW, exist_ok=True)

    html = get(LIST_URL)
    listed = parse_list(html)
    grouped = parse_grouped(html)
    print("列表页：%d 场带链接，%d 场来自内嵌 JSON" % (len(listed), len(grouped)))

    today = datetime.now(BJT).date()
    lo = today - timedelta(days=7)
    hi = today + timedelta(days=45)

    # 合并去重：优先列表页里的条目（状态更准）
    merged, seen = [], set()
    for it in listed + grouped:
        key = it["detailUrl"]
        if key in seen:
            continue
        try:
            start = datetime.strptime(it["start"], "%Y-%m-%d").date()
            end = datetime.strptime(it["end"], "%Y-%m-%d").date()
        except ValueError:
            continue
        if not include_done and not (end >= today - timedelta(days=1)):
            continue
        if not (lo <= start <= hi):
            continue
        seen.add(key)
        merged.append(it)

    merged.sort(key=lambda x: x["start"])
    print("待抓取 %d 场赛事" % len(merged))
    if dry:
        for it in merged:
            print(" -", it["status"], it["start"], "→", it["end"], it["name"])
        return

    index = []
    for it in merged:
        try:
            page = get(it["detailUrl"], referer=LIST_URL)
        except Exception as e:
            print("  跳过 %s：%s" % (it["name"], e))
            continue
        # 只保存已发布场次的页面，避免把空页面写进索引
        if "match-datetime" not in page:
            print("  跳过 %s：详情页还没有场次" % it["name"])
            continue
        fn = slug(it["name"], it["detailUrl"])
        with open(os.path.join(RAW, fn + ".html"), "w", encoding="utf-8") as f:
            f.write(page)
        it["file"] = fn + ".html"
        index.append(it)
        print("  保存 %s（%s）" % (it["name"], it["start"]))
        time.sleep(0.8)

    with open(os.path.join(RAW, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"fetchedAt": time.strftime("%Y-%m-%d %H:%M"),
                   "tournaments": index}, f, ensure_ascii=False, indent=1)
    print("OK 写入 %d 个页面 -> %s" % (len(index), RAW))


if __name__ == "__main__":
    main()
