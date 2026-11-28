# 观赛日历

按天查看体育赛程的小网页：日期切换、项目/赛事筛选、只看中国、只看金牌赛、只看白天（不熬夜）、深浅色切换。

数据每天由 GitHub Actions 自动抓取并提交，页面直接读取仓库里的 `schedule.js`。

## 打开

- 在线：`https://<你的用户名>.github.io/<仓库名>/`
- 本地：双击 `index.html`（用浏览器打开）

## 数据来源

| 项目 | 来源 |
| --- | --- |
| 斯诺克 | WPBSA 中文站（wpbsacn.com）赛事详情页 |
| 足球、篮球等 | 直播吧（zhibo8.com）首页赛程 |

抓取是纯 HTTP + Python 解析，不依赖浏览器。抓取失败时保留上一版数据，不会把页面清空。

## 自动更新

`.github/workflows/refresh.yml` 每天 **01:00 UTC（北京时间 09:00）** 运行：

1. `scripts/fetch_zhibo8.py` 抓足球/篮球；
2. `scripts/fetch_wst.py` 抓斯诺克；
3. `scripts/parse_sources.py` 合并、去重、写 `schedule.js` 与 `data/schedule.json`；
4. 有变化才提交，Pages 随后自动发布。

也可以在仓库的 **Actions → refresh-schedule → Run workflow** 手动触发。

## 本地运行

```bash
pip install -r requirements.txt
python scripts/refresh_all.py --skip-viewer
```

## 免责

只抓取公开赛程页上「已排定」的场次；开赛时间、桌号、转播频道可能临时调整，看赛前请以官方为准。
