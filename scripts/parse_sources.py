#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把抓取到本地的原始数据解析成观赛日历数据（schedule.js / data/schedule.json）。

数据来源：
  1) data/raw/wst-html/*.html   WPBSA 中文站赛事详情页（由 scripts/fetch_wst.py 抓取）
  2) data/raw/<sourceId>/*.json Sofascore 接口原始 JSON（可选，适合乒乓球等）

用法：
  python scripts/parse_sources.py
  python scripts/parse_sources.py --dry-run
"""
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RAW = os.path.join(ROOT, "data", "raw")
OUT_JS = os.path.join(ROOT, "schedule.js")
OUT_JSON = os.path.join(ROOT, "data", "schedule.json")
BJT = timezone(timedelta(hours=8))

try:
    from cn_names import is_chinese_name
except Exception:  # pragma: no cover
    def is_chinese_name(n):
        return False

try:
    import wst_lxml
except Exception:  # pragma: no cover
    wst_lxml = None

SNOOKER_ROUNDS = {
    1: "资格赛 第1轮", 2: "资格赛 第2轮", 3: "资格赛 第3轮", 4: "资格赛 第4轮",
    5: "正赛 首轮", 6: "1/8 决赛", 7: "1/4 决赛", 8: "半决赛", 9: "决赛",
}


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def is_medal(stage):
    return "决赛" in stage and "半决赛" not in stage


def duration(stage):
    return 180 if is_medal(stage) else 120


def collect_wst_html():
    folder = os.path.join(RAW, "wst-html")
    if not os.path.isdir(folder) or wst_lxml is None:
        return []
    index = load_json(os.path.join(folder, "index.json"), {})
    fetched = index.get("fetchedAt")
    by_file = {t.get("file"): t for t in index.get("tournaments", [])}
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*.html"))):
        fname = os.path.basename(path)
        meta = by_file.get(fname) or {}
        slug = fname.rsplit("-", 1)[0][:24]
        tour = meta.get("name") or "斯诺克赛事"
        # 中文站赛事名 -> 观赛日历里的赛事名
        if "英国锦标赛" in tour:
            tour = "斯诺克英国锦标赛" + ("（资格赛）" if "资格赛" in tour else "")
        elif "苏格兰公开赛" in tour:
            tour = "斯诺克苏格兰公开赛" + ("（资格赛）" if "资格赛" in tour else "")
        else:
            tour = re.sub(r"^\d{4}", "", tour).strip() or tour
            if "资格赛" in tour:
                tour = "斯诺克" + tour
            elif not tour.startswith("斯诺克"):
                tour = "斯诺克" + tour
        for m in wst_lxml.collect(path, meta):
            cn_a = is_chinese_name(m["p1"])
            cn_b = is_chinese_name(m["p2"])
            stage = m["stage"]
            out.append({
                "id": "wst-%s-%s-%s-%s" % (slug, m["date"], m["time"].replace(":", ""), abs(hash(m["p1"] + m["p2"])) % 100000),
                "date": m["date"],
                "time": m["time"],
                "sport": "斯诺克",
                "tour": tour,
                "stage": stage,
                "medal": is_medal(stage),
                "pairs": [
                    {"name": m["p1"], "code": "CN" if cn_a else "", "cn": cn_a},
                    {"name": m["p2"], "code": "CN" if cn_b else "", "cn": cn_b},
                ],
                "chan": ["咪咕"],
                "note": None,
                "cnNote": "中国德比" if (cn_a and cn_b) else "",
                "src": "WPBSA",
                "srcUrl": meta.get("detailUrl"),
                "source": "wpbsacn",
                "fetchedAt": fetched,
                "durationMin": duration(stage),
            })
    return out


def collect_sofascore():
    """Sofascore 原始 JSON（如果某天用 web_fetch 存过）。"""
    out = []
    base = os.path.join(RAW, "sofascore")
    if not os.path.isdir(base):
        return out
    meta_all = load_json(os.path.join(base, "meta.json"), {}) or {}
    for sid, meta in meta_all.items():
        folder = os.path.join(base, sid)
        evs = []
        for fn in ("next.json", "last.json", "events.json"):
            data = load_json(os.path.join(folder, fn), {})
            evs.extend(data.get("events") or [])
        for ev in evs:
            ts = ev.get("startTimestamp")
            if not ts:
                continue
            dt = datetime.fromtimestamp(ts, BJT)
            rnd = ev.get("roundInfo") or {}
            name = rnd.get("name") or ""
            stage = SNOOKER_ROUNDS.get(rnd.get("round"), name or "正赛") if meta.get("sport") == "斯诺克" else (name or "正赛")
            pairs = []
            for side in ("homeTeam", "awayTeam"):
                t = ev.get(side) or {}
                a2 = (t.get("country") or {}).get("alpha2") or ""
                cn = a2 == "CN"
                pairs.append({"name": t.get("name") or "待定", "code": "CN" if cn else a2, "cn": cn})
            out.append({
                "id": "sf-%s-%s" % (meta.get("tournamentId"), ev.get("id")),
                "date": dt.strftime("%Y-%m-%d"),
                "time": dt.strftime("%H:%M"),
                "sport": meta.get("sport", "其他"),
                "tour": meta.get("tour", "赛事"),
                "stage": stage,
                "medal": is_medal(stage),
                "pairs": pairs,
                "chan": meta.get("chan", []),
                "note": None,
                "src": "自动",
                "srcUrl": "https://www.sofascore.com/event/%s" % ev.get("id"),
                "source": "sofascore",
                "fetchedAt": meta_all.get("fetchedAt") if isinstance(meta_all, dict) else None,
                "durationMin": duration(stage),
            })
    return out


# ---------------------------------------------------------------- 直播吧（足球/篮球等）
ZHIBO8_LEAGUES = [
    # (匹配关键词, 项目, 赛事展示名, 频道)
    ("WCBA", "篮球", "WCBA 女篮联赛", ["咪咕"]),
    ("CBA", "篮球", "CBA 联赛", ["咪咕"]),
    ("NBA", "篮球", "NBA", ["咪咕", "腾讯体育"]),
    ("WNBA", "篮球", "WNBA", ["咪咕"]),
    ("NCAA", "篮球", "NCAA", []),
    ("EuroLeague", "篮球", "欧洲篮球联赛", []),
    ("欧冠", "篮球", "欧洲篮球冠军联赛", []),
    ("中超", "足球", "中超联赛", ["CCTV5", "咪咕"]),
    ("中甲", "足球", "中甲联赛", ["咪咕"]),
    ("足协杯", "足球", "中国足协杯", ["CCTV5"]),
    ("亚冠", "足球", "亚冠精英联赛", ["咪咕"]),
    ("欧冠", "足球", "欧洲冠军联赛", ["咪咕", "爱奇艺体育"]),
    ("英超", "足球", "英超联赛", ["咪咕"]),
    ("西甲", "足球", "西甲联赛", ["咪咕"]),
    ("意甲", "足球", "意甲联赛", ["咪咕"]),
    ("德甲", "足球", "德甲联赛", ["咪咕"]),
    ("法甲", "足球", "法甲联赛", ["咪咕"]),
    ("欧联", "足球", "欧联杯", ["咪咕"]),
    ("世界杯", "足球", "世界杯", ["CCTV5"]),
    ("亚洲杯", "足球", "亚洲杯", ["CCTV5"]),
    ("U17", "足球", "U17 世界杯", []),
    ("友谊", "足球", "国际友谊赛", []),
    ("欧联杯", "足球", "欧联杯", ["咪咕"]),
    ("亚冠精英", "足球", "亚冠精英联赛", ["咪咕"]),
    ("中国篮球", "篮球", "中国男篮赛事", ["CCTV5"]),
    ("东亚", "足球", "东亚足球赛事", []),
    # 国家队赛事 / 其他常见杯赛
    ("男篮世亚预", "篮球", "男篮世界杯亚洲区预选赛", ["CCTV5"]),
    ("男篮世美预", "篮球", "男篮世界杯美洲区预选赛", []),
    ("男篮世预", "篮球", "男篮世界杯预选赛", ["CCTV5"]),
    ("世预赛", "篮球", "男篮世界杯预选赛", ["CCTV5"]),
    ("亚预赛", "篮球", "男篮亚洲杯预选赛", ["CCTV5"]),
    ("NBA杯", "篮球", "NBA 杯", ["咪咕"]),
    ("欧协联", "足球", "欧协联", ["咪咕"]),
    ("世预赛", "足球", "世界杯预选赛", ["CCTV5"]),
    ("亚预赛", "足球", "亚洲杯预选赛", ["CCTV5"]),
]


# 直播吧里用来做推荐位的伪赛事，不是真实比赛
ZHIBO8_SKIP_PARTS = {"推荐属性", "篮球公园", "足球公园", "视频"}


def _pick_league(label, typ):
    parts = [p.strip() for p in (label or "").split(",") if p.strip()]
    parts = [p for p in parts if p not in ZHIBO8_SKIP_PARTS]
    sport = "篮球" if typ == "basketball" else ("足球" if typ == "football" else "其他")
    for kw, sp, name, chan in ZHIBO8_LEAGUES:
        if any(kw in p for p in parts) and sp == sport:
            return sport, name, chan
    # 兜底：跳过纯项目名，取第一个像赛事名的片段
    rest = [p for p in parts if p not in ("篮球", "足球", "综合")]
    if rest:
        return sport, rest[0] + ("" if rest[0].endswith("赛") else " " + sport), []
    return sport, ("篮球赛事" if sport == "篮球" else "足球赛事"), []


def _split_teams(teams_text):
    t = re.sub(r"<[^>]+>", " ", teams_text or "")
    t = re.sub(r"\s+", " ", t).strip()
    parts = re.split(r"\s+-\s+", t, maxsplit=1)
    if len(parts) != 2:
        return None
    a, b = parts[0].strip(), parts[1].strip()
    if not a or not b:
        return None
    return a, b


# 能确证的中国俱乐部（外战也要标 CN），避免用“上海/北京”这类泛地名误伤外国球队
CN_CLUBS = [
    "上海申花", "上海海港", "山东泰山", "北京国安", "成都蓉城", "天津津门虎", "浙江队",
    "武汉三镇", "梅州客家", "深圳新鹏城", "青岛海牛", "云南玉昆", "大连英博", "长春亚泰",
    "河南队", "沧州雄狮", "南通支云", "深圳队", "广州队",
    "上海久事", "北京首钢", "辽宁本钢", "广东宏远", "浙江广厦", "山西汾酒", "新疆广汇",
    "山东高速", "浙江稠州", "深圳新世纪", "北京控股", "广州龙狮", "南京同曦", "天津荣钢",
    "四川锦城", "江苏肯帝亚", "青岛国信", "福建浔兴", "吉林东北虎", "宁波富邦",
    "四川远达美乐", "江苏南钢", "上海浦发银行", "内蒙古农信", "东莞新彤盛", "新疆天山", "河南豫光金铅", "山东赤水河酒", "山西竹叶青酒", "武汉盛帆黄鹤", "石家庄英励", "合肥文旅",
    "山东赤水河酒", "武汉盛帆黄鹤", "山西竹叶青酒", "石家庄英励", "合肥文旅",
]


def _looks_cn(name, tour):
    """只有能确证是中国队/中国俱乐部时才标 CN。"""
    n = name or ""
    if any(w in n for w in ("中国", "国足", "国篮", "国乒", "国羽")):
        return True
    if any(c in n for c in CN_CLUBS):
        return True
    if ("CBA" in (tour or "") or "WCBA" in (tour or "")) and n:
        return True
    return False


def collect_zhibo8():
    folder = os.path.join(RAW, "zhibo8")
    html_path = os.path.join(folder, "index.html")
    if not os.path.isfile(html_path):
        return []
    meta = load_json(os.path.join(folder, "meta.json"), {}) or {}
    html = open(html_path, "r", encoding="utf-8", errors="ignore").read()
    out = []
    for li in re.finditer(r'<li\b[^>]*data-time="[^"]*"[^>]*>.*?</li>', html, re.S):
        tag = li.group(0)
        opening = tag.split(">", 1)[0]
        if 'data-time=' not in opening or 'label=' not in opening:
            continue
        label_m = re.search(r'label="([^"]*)"', opening)
        dt_m = re.search(r'data-time="([^"]*)"', opening)
        type_m = re.search(r'data-type="([^"]*)"', opening)
        if not (label_m and dt_m):
            continue
        label = label_m.group(1)
        dt = dt_m.group(1).strip()
        typ = type_m.group(1) if type_m else ""
        body = tag
        teams_m = re.search(r'<span class="_teams">(.*?)</b>', body, re.S) or \
                  re.search(r'<span class="_teams">(.*?)</span>\s*</b>', body, re.S)
        if not teams_m:
            continue
        pair = _split_teams(teams_m.group(1))
        if not pair:
            continue
        sport, tour, chan = _pick_league(label, typ)
        if sport == "其他":
            continue
        # 阶段：label 最后一段通常带轮次
        parts = [p.strip() for p in label.split(",") if p.strip()]
        stage = ""
        for p in reversed(parts):
            if re.search(r"第\s*\d+\s*轮|决赛|半决赛|小组赛|常规赛|附加赛|资格赛|首轮|1/8|1/4", p):
                stage = p
                break
        try:
            day, clock = dt.split(" ")
        except ValueError:
            continue
        cn_a, cn_b = _looks_cn(pair[0], tour), _looks_cn(pair[1], tour)
        out.append({
            "id": "zb8-%s-%s-%s" % (day, clock.replace(":", ""), abs(hash(pair[0] + pair[1])) % 100000),
            "date": day,
            "time": clock,
            "sport": sport,
            "tour": tour,
            "stage": stage,
            "medal": "决赛" in stage and "半决赛" not in stage,
            "pairs": [
                {"name": pair[0], "code": "CN" if cn_a else "", "cn": cn_a},
                {"name": pair[1], "code": "CN" if cn_b else "", "cn": cn_b},
            ],
            "chan": chan,
            "note": None,
            "cnNote": "中国球队对决" if (cn_a and cn_b) else "",
            "src": "直播吧",
            "srcUrl": "https://www.zhibo8.com/",
            "source": "zhibo8",
            "fetchedAt": meta.get("fetchedAt"),
            "durationMin": 120,
        })
    return out


def _event_key(e):
    return (e.get("date"), e.get("time"),
            tuple(sorted(p.get("name", "") for p in (e.get("pairs") or [])[:2])))


def _load_previous():
    """读取上一版数据（仓库里提交的 data/schedule.json），用于抓取失败时兜底。"""
    prev = load_json(OUT_JSON, None)
    if not prev or not isinstance(prev.get("events"), list):
        return None
    return prev


def _carry_over(prev_events, source, window=None):
    """把上一版里某个来源的场次原样带过来（只用于本次抓取失败的来源）。"""
    out = []
    for e in prev_events:
        if e.get("source") != source:
            continue
        if window is not None and e.get("date") not in window:
            continue
        e = dict(e)
        e["stale"] = True
        out.append(e)
    return out


def _atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def main():
    dry = "--dry-run" in sys.argv
    today = datetime.now(BJT).date()
    window = {str(today + timedelta(days=d)) for d in range(-1, 8)}

    fresh = {
        "wpbsacn": collect_wst_html(),
        "zhibo8": [e for e in collect_zhibo8() if e["date"] in window],
        "sofascore": collect_sofascore(),
    }
    prev = _load_previous()
    prev_events = prev.get("events", []) if prev else []

    events, status = [], {}
    for source, new_events in fresh.items():
        if new_events:
            events.extend(new_events)
            status[source] = {"count": len(new_events), "fresh": True}
        else:
            carried = _carry_over(prev_events, source, window if source == "zhibo8" else None)
            if carried:
                events.extend(carried)
                status[source] = {"count": len(carried), "fresh": False,
                                  "note": "本次抓取为空，沿用上一版数据"}
            else:
                status[source] = {"count": 0, "fresh": False}

    # 去重：同一天同一时间同一对局只留一条（新数据优先）
    uniq = {}
    for e in events:
        uniq[_event_key(e)] = e
    events = sorted(uniq.values(), key=lambda e: (e["date"], e["time"], e["id"]))

    fresh_any = any(v.get("fresh") for v in status.values())
    payload = {
        "app": "观赛日历",
        "generatedAt": datetime.now(BJT).strftime("%Y-%m-%d %H:%M"),
        "timezone": "Asia/Shanghai",
        "sources": {k: v["count"] for k, v in status.items() if v["count"]},
        "sourceStatus": status,
        "events": events,
    }

    if dry:
        print(json.dumps({"events": len(events), "sources": payload["sources"],
                          "freshAny": fresh_any}, ensure_ascii=False))
        return

    if not events:
        print("解析结果为空（所有来源都没有数据），保留上一版 schedule.js", file=sys.stderr)
        sys.exit(3)

    if not fresh_any:
        print("警告：本次所有来源都没抓到新数据，保留上一版（不重写时间戳）", file=sys.stderr)
        sys.exit(4)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    _atomic_write(OUT_JSON, json.dumps(payload, ensure_ascii=False, indent=1))
    js = "/* 由 scripts/parse_sources.py 自动生成，请勿手改。生成时间: %s */\n" % payload["generatedAt"]
    js += "window.SCHEDULE_DATA = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n"
    _atomic_write(OUT_JS, js)

    stale = [k for k, v in status.items() if v["count"] and not v.get("fresh")]
    print("OK events=%d sources=%s%s" % (
        len(events), payload["sources"],
        (" 沿用旧数据:" + ",".join(stale)) if stale else ""))


if __name__ == "__main__":
    main()
