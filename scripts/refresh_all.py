#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每天自动更新入口（纯脚本，不依赖浏览器）：
  抓直播吧 → 抓 WPBSA 中文站 → 合并解析 → 写 schedule.js / data/schedule.json
本地 Windows 运行时，若存在 DSH 侧栏插件，则顺带重新打包 viewer/client.js。

用法：
  python scripts/refresh_all.py              # 抓取 + 解析（本机会重建侧栏插件）
  python scripts/refresh_all.py --skip-viewer  # 只更新数据（GitHub Actions 用这个行为）
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(name, args):
    print("== %s ==" % name, flush=True)
    t0 = time.time()
    r = subprocess.run([PY] + args, cwd=ROOT)
    print("-- %s exit=%s %.1fs" % (name, r.returncode, time.time() - t0), flush=True)
    return r.returncode


def main():
    skip_viewer = ("--skip-viewer" in sys.argv or bool(os.environ.get("GITHUB_ACTIONS"))
                   or os.name != "nt")
    # 两个抓取源互不依赖：一个失败不影响另一个
    rc_zb = run("fetch_zhibo8", [os.path.join("scripts", "fetch_zhibo8.py")])
    rc_wst = run("fetch_wst", [os.path.join("scripts", "fetch_wst.py")])

    rc_parse = run("parse", [os.path.join("scripts", "parse_sources.py")])
    if rc_parse != 0:
        # 3=完全没有数据；4=全部来源沿用旧数据 —— 两种情况都保留上一版
        print("解析未产生新数据（exit=%d），保留上一版 schedule.js" % rc_parse, flush=True)
        return rc_parse

    if skip_viewer:
        print("跳过侧栏插件打包（非本机或显式跳过）", flush=True)
    else:
        rc_view = run("build_viewer", [os.path.join("scripts", "build_viewer.py")])
        if rc_view != 0:
            print("内嵌页面打包失败；独立网页已更新，DSH 面板仍是旧数据", flush=True)
            return 3

    print("更新完成：%s" % time.strftime("%Y-%m-%d %H:%M"), flush=True)
    if rc_zb != 0 or rc_wst != 0:
        print("注意：有抓取源失败，失败的来源沿用上一版数据", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
