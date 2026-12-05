#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""时光博物馆 · 每日展厅生成器
每天抓取公开免费数据源，生成当天的静态展厅页面。
纯 Python 标准库，单个数据源失败只跳过该展品，绝不让脚本崩溃。
"""
import json
import os
import re
import sys
import html as html_mod
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, date, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Asia/Shanghai")
except Exception:
    TZ = timezone(timedelta(hours=8))

BASE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(BASE, "docs")
START = date(2026, 12, 5)  # 第 001 号展厅的日期
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}


def fetch(url, timeout=25, headers=None, as_json=False):
    """抓取 URL，失败返回 None。"""
    h = dict(UA)
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        text = raw.decode("utf-8", errors="replace")
        return json.loads(text) if as_json else text
    except Exception as e:
        print(f"[fetch fail] {url} -> {e}", file=sys.stderr)
        return None


# ---------------- 天气墙（Open-Meteo，无哈尔滨） ----------------
CITIES = [
    ("北京", 39.9042, 116.4074), ("天津", 39.0842, 117.2000),
    ("石家庄", 38.0428, 114.5149), ("太原", 37.8706, 112.5489),
    ("呼和浩特", 40.8415, 111.7332), ("沈阳", 41.8057, 123.4315),
    ("长春", 43.8868, 125.3245), ("上海", 31.2304, 121.4737),
    ("南京", 32.0603, 118.7969), ("杭州", 30.2741, 120.1551),
    ("合肥", 31.8206, 117.2272), ("福州", 26.0745, 119.2965),
    ("南昌", 28.6829, 115.8579), ("济南", 36.6512, 117.1201),
    ("郑州", 34.7466, 113.6254), ("武汉", 30.5928, 114.3055),
    ("长沙", 28.2282, 112.9388), ("广州", 23.1291, 113.2644),
    ("深圳", 22.5431, 114.0579), ("南宁", 22.8170, 108.3665),
    ("海口", 20.0440, 110.1999), ("重庆", 29.5630, 106.5516),
    ("成都", 30.5728, 104.0668), ("贵阳", 26.6470, 106.6302),
    ("昆明", 24.8801, 102.8329), ("拉萨", 29.6520, 91.1721),
    ("西安", 34.3416, 108.9398), ("兰州", 36.0611, 103.8343),
    ("西宁", 36.6171, 101.7782), ("银川", 38.4872, 106.2309),
    ("乌鲁木齐", 43.8256, 87.6168), ("三亚", 18.2528, 109.5119),
]

WMO = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
       51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨", 56: "冻雨", 57: "冻雨",
       61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
       71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒", 80: "阵雨",
       81: "阵雨", 82: "暴雨", 85: "阵雪", 86: "阵雪", 95: "雷阵雨",
       96: "雷阵雨伴冰雹", 99: "雷阵雨伴冰雹"}


def get_weather():
    lats = ",".join(str(c[1]) for c in CITIES)
    lons = ",".join(str(c[2]) for c in CITIES)
    url = ("https://api.open-meteo.com/v1/forecast?latitude=" + lats +
           "&longitude=" + lons +
           "&daily=temperature_2m_max,temperature_2m_min,weather_code"
           "&timezone=Asia%2FShanghai&forecast_days=1")
    data = fetch(url, as_json=True)
    if not data:
        return None
    if isinstance(data, dict):
        data = [data]
    out = []
    for (name, _, _), item in zip(CITIES, data):
        try:
            d = item["daily"]
            out.append({
                "city": name,
                "max": d["temperature_2m_max"][0],
                "min": d["temperature_2m_min"][0],
                "desc": WMO.get(d["weather_code"][0], "—"),
            })
        except Exception:
            continue
    return out or None


# ---------------- 微博热搜 ----------------
def _weibo_items(band_list):
    items = []
    for b in band_list or []:
        word = b.get("word") or b.get("note") or b.get("name")
        if word:
            items.append({"title": word, "hot": b.get("num", "")})
        if len(items) >= 10:
            break
    return items


def get_weibo():
    hdr = {"Referer": "https://weibo.com/"}
    # 源 1：hot_band 接口（band_list）
    d1 = fetch("https://weibo.com/ajax/statuses/hot_band",
               headers=hdr, as_json=True)
    if d1 and isinstance(d1.get("data"), dict):
        items = _weibo_items(d1["data"].get("band_list"))
        if items:
            return items
    # 源 2：side/hotSearch 接口（realtime）
    d2 = fetch("https://weibo.com/ajax/side/hotSearch",
               headers=hdr, as_json=True)
    if d2 and isinstance(d2.get("data"), dict):
        items = _weibo_items(d2["data"].get("realtime"))
        if items:
            return items
    # 源 3：备用聚合源
    d3 = fetch("https://api.vvhan.com/api/hotlist/wbHot", as_json=True)
    items = []
    if d3 and d3.get("data"):
        for b in d3["data"][:10]:
            t = b.get("title")
            if t:
                items.append({"title": t, "hot": b.get("hot", "")})
    return items or None


# ---------------- 新闻头条（RSS） ----------------
def parse_rss(text, limit=8):
    items = []
    if not text:
        return items
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except Exception:
        return items
    for it in root.iter("item"):
        title = it.findtext("title") or ""
        link = it.findtext("link") or ""
        src_el = it.find("source")
        source = src_el.text if src_el is not None and src_el.text else ""
        title = title.strip()
        if not title:
            continue
        # Google News 标题常以 " - 来源" 结尾
        if " - " in title and not source:
            parts = title.rsplit(" - ", 1)
            title, source = parts[0], parts[1]
        items.append({"title": title, "link": link.strip(), "source": source})
        if len(items) >= limit:
            break
    return items


def get_news():
    text = fetch("https://news.google.com/rss?hl=zh-CN&gl=CN&ceid=CN:zh-Hans")
    items = parse_rss(text)
    if items:
        return items
    text2 = fetch("https://www.chinanews.com.cn/rss/scroll-news.xml")
    items = parse_rss(text2)
    for it in items:
        it["source"] = it["source"] or "中国新闻网"
    return items or None


# ---------------- 今日物价（stooq） ----------------
def get_prices():
    specs = [("黄金（美元/盎司）", "xauusd", 2),
             ("原油 WTI（美元/桶）", "cl.f", 2),
             ("美元兑人民币", "usdcny", 4)]
    yahoo = {"xauusd": "GC=F", "cl.f": "CL=F", "usdcny": "CNY=X"}
    out = []
    for label, sym, nd in specs:
        val = None
        text = fetch(f"https://stooq.com/q/l/?s={sym}&f=sd2t2ohlcv&h&e=csv")
        if text:
            lines = [ln for ln in text.strip().splitlines() if ln.strip()]
            if len(lines) >= 2:
                parts = lines[1].split(",")
                try:
                    val = float(parts[6])
                except Exception:
                    val = None
        if val is None and sym in yahoo:
            data = fetch("https://query1.finance.yahoo.com/v8/finance/chart/"
                         + urllib.request.quote(yahoo[sym]), as_json=True)
            try:
                val = float(data["chart"]["result"][0]["meta"]
                            ["regularMarketPrice"])
            except Exception:
                val = None
        if val is None and sym == "xauusd":
            data = fetch("https://api.gold-api.com/price/XAU", as_json=True)
            try:
                val = float(data["price"])
            except Exception:
                val = None
        if val is None and sym == "usdcny":
            data = fetch("https://open.er-api.com/v6/latest/USD", as_json=True)
            try:
                val = float(data["rates"]["CNY"])
            except Exception:
                val = None
        if val is not None:
            out.append({"name": label, "value": f"{val:.{nd}f}"})
    return out or None


# ---------------- 历史上的今天（中文维基） ----------------
def get_history(today):
    # 首选 Wikimedia 官方 onthisday 接口
    url = (f"https://api.wikimedia.org/feed/v1/wikipedia/zh/onthisday/"
           f"events/{today.month:02d}/{today.day:02d}")
    data = fetch(url, as_json=True,
                 headers={"User-Agent": "TimeMuseumBot/1.0 "
                          "(https://github.com/yztutu/time-museum)"})
    if data and data.get("events"):
        items = []
        for ev in data["events"]:
            year = ev.get("year")
            text = (ev.get("text") or "").strip()
            if year and text:
                items.append(f"{year}年：{text}")
            if len(items) >= 8:
                break
        if items:
            return items
    title = f"{today.month}月{today.day}日"
    url = ("https://zh.wikipedia.org/w/index.php?title=" +
           urllib.request.quote(title) + "&action=raw")
    text = fetch(url, headers={"User-Agent": "TimeMuseumBot/1.0 "
                               "(https://github.com/yztutu/time-museum)"})
    if not text:
        return None
    m = re.search(r"==\s*大事记\s*==(.*?)(?:\n==[^=]|\Z)", text, re.S)
    if not m:
        return None
    items = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("*"):
            continue
        line = line.lstrip("* ").strip()
        line = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", line)
        line = re.sub(r"\{\{[^}]*\}\}", "", line)
        line = re.sub(r"<[^>]+>", "", line).strip()
        line = re.sub(r"'{2,3}", "", line)
        if line and re.match(r"^\d{1,4}年", line):
            items.append(line)
        if len(items) >= 8:
            break
    return items or None


# ---------------- 今日一图（NASA APOD，备用维基每日图片） ----------------
def get_apod():
    data = fetch("https://api.nasa.gov/planetary/apod?api_key=DEMO_KEY",
                 as_json=True)
    if data and data.get("title"):
        url = data.get("url", "")
        if data.get("media_type") == "video":
            url = data.get("thumbnail_url") or url
        return {"title": data.get("title", ""),
                "desc": (data.get("explanation", "") or "")[:300],
                "url": url,
                "media": data.get("media_type", "image"),
                "source": "NASA APOD"}
    # 备用：Wikimedia 每日特色图片（DEMO_KEY 在共享 IP 上常被限流）
    now = datetime.now(TZ)
    url = (f"https://api.wikimedia.org/feed/v1/wikipedia/en/featured/"
           f"{now.year}/{now.month:02d}/{now.day:02d}")
    data = fetch(url, as_json=True,
                 headers={"User-Agent": "TimeMuseumBot/1.0 "
                          "(https://github.com/yztutu/time-museum)"})
    try:
        img = data["image"]
        thumb = (img.get("thumbnail") or {}).get("source", "")
        orig = (img.get("originalImage") or {}).get("source", "")
        desc = ((img.get("description") or {}).get("text") or "")[:300]
        title = (img.get("title") or "每日图片").replace("File:", "")
        if thumb or orig:
            return {"title": title, "desc": desc,
                    "url": thumb or orig, "media": "image",
                    "source": "维基共享资源 · 每日图片"}
    except Exception:
        pass
    return None


# ---------------- 页面生成 ----------------
WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,'PingFang SC',
'Microsoft YaHei',sans-serif;background:#f5f1e8;color:#26221c}
header{background:linear-gradient(135deg,#3b2f23,#6b543a);color:#f7ead2;
padding:28px 18px 20px;text-align:center}
header h1{margin:0;font-size:30px;letter-spacing:6px}
header .sub{margin-top:8px;font-size:14px;opacity:.9}
header .no{display:inline-block;margin-top:10px;border:1px solid #d9c08a;
border-radius:999px;padding:3px 14px;font-size:13px;color:#ecd9a8}
main{max-width:720px;margin:0 auto;padding:14px}
.card{background:#fffdf8;border:1px solid #e3d9c4;border-radius:14px;
padding:16px;margin:0 0 14px;box-shadow:0 1px 3px rgba(80,60,20,.06)}
.card h2{margin:0 0 10px;font-size:18px;color:#5a4326}
.card .src{font-size:12px;color:#9a8a6d;margin-top:10px}
.card.missing{opacity:.65}
ol,ul{margin:0;padding-left:20px}li{margin:5px 0;line-height:1.5}
.wall{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:8px}
.city{background:#f3ecdc;border-radius:10px;padding:8px;text-align:center}
.city .n{font-weight:600}.city .t{font-size:15px;color:#8a5a1d}
.city .d{font-size:12px;color:#7a6c52}
.price{display:flex;justify-content:space-between;border-bottom:1px dashed #e0d4b8;padding:7px 0}
.price b{color:#8a5a1d}
img.apod{width:100%;border-radius:10px}
details summary{cursor:pointer;color:#8a5a1d;font-size:14px}
details p{line-height:1.6;color:#4a4234;font-size:14px}
footer{text-align:center;color:#9a8a6d;font-size:12px;padding:8px 0 28px}
.archive a{display:inline-block;margin:3px;padding:5px 12px;background:#efe6cf;
border-radius:999px;color:#5a4326;text-decoration:none;font-size:13px}
a{color:#8a5a1d}
"""


def esc(s):
    return html_mod.escape(str(s), quote=True)


def card(title, body, source, missing=False):
    cls = "card missing" if missing else "card"
    src = f'<div class="src">来源：{esc(source)}</div>' if source else ""
    return f'<section class="{cls}"><h2>{esc(title)}</h2>{body}{src}</section>'


def render(today, no, data, index, prefix=""):
    ds = today.isoformat()
    wd = WEEKDAYS[today.weekday()]
    parts = []
    parts.append(f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>时光博物馆 · {ds}</title><style>{CSS}</style></head><body>
<header><h1>时光博物馆</h1>
<div class="sub">{today.year} 年 {today.month} 月 {today.day} 日 · {wd}</div>
<div class="no">第 {no:03d} 号展厅</div></header><main>""")

    # 新闻头条
    if data.get("news"):
        lis = "".join(
            f'<li><a href="{esc(n["link"])}">{esc(n["title"])}</a>'
            + (f'（{esc(n["source"])}）' if n.get("source") else "") + "</li>"
            for n in data["news"])
        parts.append(card("🗞 今日头条", f"<ol>{lis}</ol>", "Google 新闻 / 中国新闻网 RSS"))
    else:
        parts.append(card("🗞 今日头条", "<p>该展品今日缺失（数据源抓取失败）。</p>", "", True))

    # 热搜
    if data.get("weibo"):
        lis = "".join(
            f'<li>{esc(w["title"])}'
            + (f' <span style="color:#b08a3e">热度 {esc(w["hot"])}</span>' if w.get("hot") else "")
            + "</li>" for w in data["weibo"])
        parts.append(card("🔥 全网热搜 · 微博前十", f"<ol>{lis}</ol>", "微博热搜公开接口"))
    else:
        parts.append(card("🔥 全网热搜 · 微博前十", "<p>该展品今日缺失（数据源抓取失败）。</p>", "", True))

    # 天气墙
    if data.get("weather"):
        cells = "".join(
            f'<div class="city"><div class="n">{esc(c["city"])}</div>'
            f'<div class="t">{c["min"]:.0f}° ~ {c["max"]:.0f}°</div>'
            f'<div class="d">{esc(c["desc"])}</div></div>'
            for c in data["weather"])
        parts.append(card("🌦 全国天气墙", f'<div class="wall">{cells}</div>', "Open-Meteo"))
    else:
        parts.append(card("🌦 全国天气墙", "<p>该展品今日缺失（数据源抓取失败）。</p>", "", True))

    # 物价
    if data.get("prices"):
        rows = "".join(
            f'<div class="price"><span>{esc(p["name"])}</span><b>{esc(p["value"])}</b></div>'
            for p in data["prices"])
        parts.append(card("💰 今日物价", rows, "Stooq 行情"))
    else:
        parts.append(card("💰 今日物价", "<p>该展品今日缺失（数据源抓取失败）。</p>", "", True))

    # 历史上的今天
    if data.get("history"):
        lis = "".join(f"<li>{esc(h)}</li>" for h in data["history"])
        parts.append(card("📜 历史上的今天", f"<ul>{lis}</ul>", "中文维基百科"))
    else:
        parts.append(card("📜 历史上的今天", "<p>该展品今日缺失（数据源抓取失败）。</p>", "", True))

    # 今日一图
    ap = data.get("apod")
    if ap and ap.get("url"):
        body = (f'<img class="apod" src="{esc(ap["url"])}" alt="{esc(ap["title"])}">'
                f'<p><b>{esc(ap["title"])}</b></p>'
                f'<details><summary>展开说明</summary><p>{esc(ap["desc"])}</p></details>')
        parts.append(card("🖼 今日一图", body, ap.get("source", "NASA APOD")))
    else:
        parts.append(card("🖼 今日一图", "<p>该展品今日缺失（数据源抓取失败）。</p>", "", True))

    # 往日展厅索引
    if index:
        links = "".join(
            f'<a href="{prefix}days/{esc(e["date"])}.html">{esc(e["date"])} · 第 {e["no"]:03d} 号</a>'
            for e in index)
        parts.append(f'<section class="card archive"><h2>🏛 往日展厅</h2>{links}</section>')

    parts.append("""</main><footer>时光博物馆 · 每天自动存档今天 · 数据来自公开免费来源</footer>
</body></html>""")
    return "".join(parts)


def main():
    today = datetime.now(TZ).date()
    no = (today - START).days + 1
    if no < 1:
        no = 1
    data = {}
    for key, fn in [("weather", get_weather), ("weibo", get_weibo),
                    ("news", get_news), ("prices", get_prices),
                    ("history", lambda: get_history(today)),
                    ("apod", get_apod)]:
        try:
            data[key] = fn()
        except Exception as e:
            print(f"[{key} fail] {e}", file=sys.stderr)
            data[key] = None
        print(f"{key}: {'ok' if data[key] else 'missing'}")

    os.makedirs(os.path.join(DOCS, "days"), exist_ok=True)
    os.makedirs(os.path.join(DOCS, "data"), exist_ok=True)

    # 原始数据存档
    with open(os.path.join(DOCS, "data", today.isoformat() + ".json"),
              "w", encoding="utf-8") as f:
        json.dump({"date": today.isoformat(), "no": no, "data": data},
                  f, ensure_ascii=False, indent=1, default=str)

    # 日期索引
    idx_path = os.path.join(DOCS, "index.json")
    index = []
    if os.path.exists(idx_path):
        try:
            with open(idx_path, encoding="utf-8") as f:
                index = json.load(f)
        except Exception:
            index = []
    index = [e for e in index if e.get("date") != today.isoformat()]
    index.append({"date": today.isoformat(), "no": no})
    index.sort(key=lambda e: e["date"], reverse=True)
    with open(idx_path, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)

    with open(os.path.join(DOCS, "days", today.isoformat() + ".html"),
              "w", encoding="utf-8") as f:
        f.write(render(today, no, data, index, prefix="../"))
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as f:
        f.write(render(today, no, data, index))
    print(f"done: {today} no={no}")


if __name__ == "__main__":
    main()
