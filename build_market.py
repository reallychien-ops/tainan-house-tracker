#!/usr/bin/env python3
"""台南各區實價登錄行情（2021 起，每年 × 透天／有電梯／無電梯）→ market.json，App「行情」頁讀它。
資料：內政部實價登錄開放資料，每季一個台南（D）買賣檔，存在 lvr_raw/（不進 git）。
update() 由 daily_tracker 每天呼叫：下一季檔案出來了才下載＋重算，平常只是一個小請求。

篩選：房地交易、住家用、只有 1 棟建物；排除親友／特殊關係、協議價購、政府標售、未辦繼承、畸零地、
增建／頂加／陽台外推／未登記建物／夾層（坪數不準；只排大樓公寓，老透天大多有增建，排掉樣本少一半又偏）、
含車位卻沒拆車位價（單價會被灌水）。
單價＝(總價−車位價)÷(建物坪−車位坪)；透天含土地，所以另外給總價。中位數，各年各類筆數 <10 標參考。
每類再拆「新屋」（預售屋交屋或屋齡 5 年內）／「二手 5–20 年」／「二手 20 年以上」（沒填建築完成年月的不算）：
預售大量交屋那年整體中位數會被拉高（永康大樓 2023 年 20→33 萬/坪，二手其實 18→20），所以新舊一定要分開看。
漲幅＝「最早兩年」對「最近兩年」各自合併算中位數（兩段都要 ≥ CHG_MIN_N 筆）：小區一年才 10 筆，逐年比會被一兩間拉偏（官田 2024 一年 +82%）。
"""

import os
import re
import csv
import json
import glob
import datetime
import statistics
import unicodedata
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE_DIR, "lvr_raw")
OUT = os.path.join(BASE_DIR, "market.json")
DEALS = os.path.join(BASE_DIR, "deals")  # 每區一檔逐筆成交，App 行情頁搜路名畫盒鬚圖用
URL = "https://plvr.land.moi.gov.tw/DownloadSeason?season={}&fileName=D_lvr_land_A.csv"
FIRST_YEAR = 2021
CHG_MIN_N = 20
PING = 3.30579
TYPES = {"透天厝": "house", "住宅大樓(11層含以上有電梯)": "elev", "華廈(10層含以下有電梯)": "elev",
         "公寓(5樓含以下無電梯)": "walkup"}
SKIP = re.compile(r"親友|特殊關係|協議價購|政府機關|未辦繼承|畸零地|僅車位|法院|拍賣|債權")
SKIP_AREA = re.compile(r"增建|頂樓加蓋|陽台外推|未登記建物|夾層")


def seasons_on_disk():
    return sorted(os.path.basename(f)[2:7] for f in glob.glob(os.path.join(RAW, "D_*_A.csv")))


def next_season(s):
    y, q = int(s[:3]), int(s[4])
    return f"{y + q // 4}S{q % 4 + 1}"


def download(season):
    """抓得到回 True；還沒公布時網站回一小段 HTML。"""
    body = urllib.request.urlopen(URL.format(season), timeout=60).read()
    if not body.startswith("﻿鄉鎮市區".encode()) and not body.startswith("鄉鎮市區".encode()):
        return False
    with open(os.path.join(RAW, f"D_{season}_A.csv"), "wb") as f:
        f.write(body)
    return True


def num(x):
    try:
        return float(x)
    except ValueError:
        return 0.0


def load_rows():
    for f in sorted(glob.glob(os.path.join(RAW, "D_*_A.csv"))):
        with open(f, encoding="utf-8-sig") as fh:
            r = csv.reader(fh)
            h = next(r)
            next(r)  # 英文欄名
            for x in r:
                yield dict(zip(h, x))


def build():
    groups = {}   # (district, year, type, new|mid|old) → {"unit": [], "total": []}
    seen = set()
    deals = {}    # district → [[年月, 門牌, 類型, 屋齡段, 屋齡, 坪, 總價萬, 單價]]
    for x in load_rows():
        t = TYPES.get(x["建物型態"])
        if not t or not x["交易標的"].startswith("房地") or x["主要用途"] != "住家用":
            continue
        if "建物1車位" not in x["交易筆棟數"] or SKIP.search(x["備註"]) or x["編號"] in seen:
            continue
        if t != "house" and SKIP_AREA.search(x["備註"]):
            continue
        seen.add(x["編號"])  # 同一筆會在兩季檔重複出現（更正）
        d = x["交易年月日"]
        year = int(d[:-4]) + 1911 if d[:-4].isdigit() else 0
        if year < FIRST_YEAR:
            continue
        total, area = num(x["總價元"]), num(x["建物移轉總面積平方公尺"])
        p_price, p_area = num(x["車位總價元"]), num(x["車位移轉總面積平方公尺"])
        if "車位0" not in x["交易筆棟數"] and p_price == 0:
            continue
        area_ping = (area - p_area) / PING
        if total <= 0 or area_ping < 8:
            continue
        unit = (total - p_price) / area_ping / 1e4
        if not 3 <= unit <= 150:
            continue
        built = x["建築完成年月"][:-4]
        age = year - (int(built) + 1911) if built.isdigit() else None
        if "預售屋" in x["備註"]:
            seg = "new"
        elif not built.isdigit():
            continue  # 沒填屋齡分不了段（透天約 1%）
        else:
            seg = "new" if age <= 5 else "mid" if age <= 20 else "old"
        addr = unicodedata.normalize("NFKC", x["土地位置建物門牌"]).replace("臺南市" + x["鄉鎮市區"], "")
        deals.setdefault(x["鄉鎮市區"], []).append([int(d[:-2]) + 191100, addr, t[0], seg[0],
                                                  age,
                                                  round(area_ping, 1), round((total - p_price) / 1e4), round(unit, 1)])
        for k in (year, "y" + str(year)):  # y2021…：留給漲幅的兩段合併用
            g = groups.setdefault((x["鄉鎮市區"], k, t, seg), {"unit": [], "total": []})
            g["unit"].append(unit)
            g["total"].append((total - p_price) / 1e4)

    seasons = seasons_on_disk()
    years = sorted({k[1] for k in groups if isinstance(k[1], int)})
    periods = {"from": years[:2], "to": years[-2:]}
    districts = {}
    for (dist, t, seg) in {(k[0], k[2], k[3]) for k in groups}:
        node = districts.setdefault(dist, {}).setdefault(t, {}).setdefault(seg, {})
        for name, ys in periods.items():
            u = [v for y in ys for v in groups.get((dist, f"y{y}", t, seg), {}).get("unit", [])]
            tt = [v for y in ys for v in groups.get((dist, f"y{y}", t, seg), {}).get("total", [])]
            if u:
                node[name] = {"n": len(u), "unit": round(statistics.median(u), 1), "total": round(statistics.median(tt))}
    for (dist, year, t, seg), g in groups.items():
        if not isinstance(year, int):
            continue
        districts.setdefault(dist, {}).setdefault(t, {}).setdefault(seg, {})[str(year)] = {
            "n": len(g["unit"]),
            "unit": round(statistics.median(g["unit"]), 1),
            "total": round(statistics.median(g["total"])),
        }
    last = seasons[-1]
    data = {
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "source": "內政部不動產交易實價查詢服務網 開放資料（台南市 不動產買賣）",
        "seasons": f"{seasons[0]}～{last}",
        "last_year_months": f"{int(last[:3]) + 1911} 年只到 {int(last[4]) * 3} 月",
        "years": years,
        "types": {"house": "透天", "elev": "有電梯（大樓＋華廈）", "walkup": "無電梯（公寓）"},
        "segs": {"new": "新屋（預售交屋／5 年內）", "mid": "二手 5–20 年", "old": "二手 20 年以上"},
        "min_n": 10,
        "chg_min_n": CHG_MIN_N,
        "periods": periods,
        "districts": districts,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.makedirs(DEALS, exist_ok=True)
    for dist, rows in deals.items():
        with open(os.path.join(DEALS, f"{dist}.json"), "w", encoding="utf-8") as f:
            json.dump(sorted(rows), f, ensure_ascii=False, separators=(",", ":"))
    return data


def update():
    """daily_tracker 每天叫：有新一季才下載＋重算，回傳新抓到的季別（沒有就空清單）。"""
    os.makedirs(RAW, exist_ok=True)
    got = []
    s = next_season(seasons_on_disk()[-1])
    while download(s):
        got.append(s)
        s = next_season(s)
    if got or not os.path.exists(OUT):
        build()
    return got


if __name__ == "__main__":
    d = build()
    print(d["seasons"], len(d["districts"]), "區")
