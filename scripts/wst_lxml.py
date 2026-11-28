# -*- coding: utf-8 -*-
"""用 lxml 解析 WPBSA 中文站赛事详情页。被 parse_sources.py 调用。

页面有两种结构：
  - 资格赛/进行中的赛事：<div class="match-round" id="round-第N轮"> 包住多张 match-card；
  - 刚排期、还没开打的赛事：只有一层 match-card，轮次写在卡片内的 match-round-info。
这里逐张卡片解析，轮次优先读卡片内的 match-round-info，兼容两种结构。
"""
import re
from datetime import datetime, timezone, timedelta

from lxml import html as LH

BJT = timezone(timedelta(hours=8))
SNOOKER_ROUNDS = {
    1: "资格赛 第1轮", 2: "资格赛 第2轮", 3: "资格赛 第3轮", 4: "资格赛 第4轮",
    5: "正赛 首轮", 6: "1/8 决赛", 7: "1/4 决赛", 8: "半决赛", 9: "决赛",
}


def _text(el):
    return " ".join(x.strip() for x in el.itertext() if x.strip())


def _round_name(card, doc):
    info = card.xpath('.//div[contains(@class,"match-round-info")]')
    if info:
        raw = _text(info[0])
        raw = re.sub(r"^[^\u4e00-\u9fa5A-Za-z0-9]+", "", raw).strip()
        if raw:
            return raw
    # 退回最近的轮次标题
    for anc in card.iterancestors():
        titles = anc.xpath('.//span[contains(@class,"round-title-text")]')
        if titles:
            return _text(titles[0])
    return ""


def _max_round(doc):
    nums = []
    for el in doc.xpath('//span[contains(@class,"round-title-text")] | //div[contains(@class,"match-round-info")]'):
        m = re.search(r'第\s*(\d+)\s*轮', _text(el))
        if m:
            nums.append(int(m.group(1)))
    return max(nums) if nums else 0


def _stage(raw, rno, max_round, tour_name):
    """资格赛用固定轮次名；正赛按赛制把最后几轮映射成决赛/半决赛/1/4。"""
    if "资格赛" in (tour_name or ""):
        return SNOOKER_ROUNDS.get(rno, raw or "资格赛")
    if not rno:
        return raw or "正赛"
    if max_round <= 5:
        # 32 人正赛：首轮 → 1/8 → 1/4 → 半决赛 → 决赛
        return {1: "正赛 首轮", 2: "1/8 决赛", 3: "1/4 决赛",
                4: "半决赛", 5: "决赛"}.get(rno, "第%d轮" % rno)
    # 人数更多的赛事（如单局限时赛）：只给最后四轮贴决赛阶段标签
    tail = {0: "决赛", 1: "半决赛", 2: "1/4 决赛", 3: "1/8 决赛"}
    left = max_round - rno
    if left in tail:
        return tail[left]
    return "第%d轮" % rno


def collect(path, meta):
    doc = LH.parse(path).getroot()
    max_round = _max_round(doc)
    tour_name = (meta or {}).get("name", "")
    events, seen = [], set()
    for card in doc.xpath('//div[contains(@class,"match-card") and not(contains(@class,"match-card-"))]'):
        dt_el = card.xpath('.//div[contains(@class,"match-datetime")]')
        if not dt_el:
            continue
        dm = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日\s+(\d{1,2}:\d{2})', _text(dt_el[0]))
        if not dm:
            continue
        names = []
        for pc in card.xpath('.//div[contains(@class,"player-container")]'):
            h = pc.xpath('.//h4')
            n = _text(h[0]) if h else ""
            if not n:
                # 未开打的场次，对手名字只在头像 alt 里
                alt = pc.xpath('.//img/@alt')
                n = alt[0].strip() if alt else ""
            n = re.sub(r'（[^）]*）', '', n).strip()
            if n:
                names.append(n)
        # 未开打的场次，对手可能还没产生（页面里是空名字 + 默认头像）
        if len(names) == 1:
            names.append("待定")
        if len(names) < 2:
            continue
        y, mo, d, tm = dm.groups()
        try:
            ts = datetime(int(y), int(mo), int(d), int(tm.split(":")[0]), int(tm.split(":")[1]), tzinfo=BJT)
        except ValueError:
            continue
        raw_round = _round_name(card, doc)
        m = re.search(r'第\s*(\d+)\s*轮', raw_round)
        rno = int(m.group(1)) if m else 0
        stage = _stage(raw_round, rno, max_round, tour_name)
        key = (ts.strftime("%Y-%m-%d %H:%M"), names[0], names[1])
        if key in seen:
            continue
        seen.add(key)
        events.append({
            "date": ts.strftime("%Y-%m-%d"),
            "time": tm,
            "stage": stage,
            "p1": names[0],
            "p2": names[1],
        })
    return events
