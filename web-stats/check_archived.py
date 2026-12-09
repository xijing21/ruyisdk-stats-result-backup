#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_archived.py — 预检查目标周期是否已成功归档（双线触发去重）

用途:
  在 workflow 采集之前判断"目标周期"是否已有成功归档，避免 GitHub 兜底 run
  延迟到周三/2号后重复采集，产生跨日冗余目录与重复数据。

退出码:
  0 = 已归档（跳过本次采集）
  1 = 未归档（执行采集）
  2 = 参数错误

判定（两个条件同时成立才算已归档）:
  1. 目标归档目录下存在 api_dashboard_*.json
  2. 对应 dashboard CSV 中存在该周期的记录
     - weekly : 归档目录日期落在 [目标周二, 目标周二+7)，CSV stat_time 同窗口
     - monthly: 归档目录 = 数据所属月 YYYYMM，CSV stat_time 同月前缀

用法:
  python check_archived.py --period weekly  --target 20261201
  python check_archived.py --period monthly --target 202611
"""
import argparse, csv, io, sys
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent


def read_rows(path):
    if not path.exists():
        return []
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return []
    return list(csv.DictReader(io.StringIO(text)))


def parse_stat(value):
    try:
        return datetime.strptime(value.strip(), "%Y/%m/%d %H:%M")
    except (ValueError, AttributeError):
        return None


def has_dashboard_json(directory):
    return directory.is_dir() and any(directory.glob("api_dashboard_*.json"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=["weekly", "monthly"], required=True)
    ap.add_argument("--target", required=True,
                    help="weekly=目标周二 YYYYMMDD；monthly=数据所属月 YYYYMM")
    args = ap.parse_args()

    if args.period == "weekly":
        try:
            tue = datetime.strptime(args.target, "%Y%m%d")
        except ValueError:
            print(f"[ERROR] weekly target 应为 YYYYMMDD: {args.target}")
            return 2
        hi = tue + timedelta(days=7)
        # stat_time 取 API last_updated，通常比执行日早 0~2 天（历史可见周一/周日），
        # 故 CSV 判定窗口前移 2 天；上周二的 last_updated 最早也在 tue-9，不会误判。
        csv_lo = tue - timedelta(days=2)

        # 条件 1: 归档目录内有 dashboard JSON（目录名 = 执行日，含延迟到周三的情形）
        dir_hit = None
        for d in (BASE / "results-weekly").glob("*"):
            if not d.is_dir():
                continue
            try:
                day = datetime.strptime(d.name, "%Y%m%d")
            except ValueError:
                continue
            if tue <= day < hi and has_dashboard_json(d):
                dir_hit = d.name
                break

        # 条件 2: CSV 有该窗口的记录
        csv_hit = None
        for r in read_rows(BASE / "dashboard_weekly.csv"):
            t = parse_stat(r.get("stat_time", ""))
            if t and csv_lo <= t < hi:
                csv_hit = r["stat_time"]
                break

        print(f"[weekly] 目标周二={args.target} 目录窗口=[{tue:%Y%m%d},{hi:%Y%m%d}) "
              f"CSV窗口=[{csv_lo:%Y%m%d},{hi:%Y%m%d}) "
              f"目录命中={dir_hit or '无'} stat_time命中={csv_hit or '无'}")
        archived = bool(dir_hit and csv_hit)

    else:
        try:
            datetime.strptime(args.target, "%Y%m")
        except ValueError:
            print(f"[ERROR] monthly target 应为 YYYYMM: {args.target}")
            return 2

        # 条件 1: 数据所属月目录内有 dashboard JSON
        d = BASE / "results-monthly" / args.target
        dir_hit = d.name if has_dashboard_json(d) else None

        # 条件 2: CSV 有该月前缀的记录
        prefix = f"{args.target[:4]}/{int(args.target[4:])}/"
        csv_hit = None
        for r in read_rows(BASE / "dashboard_monthly.csv"):
            if r.get("stat_time", "").strip().startswith(prefix):
                csv_hit = r["stat_time"]
                break

        print(f"[monthly] 数据月={args.target} 目录命中={dir_hit or '无'} "
              f"stat_time命中={csv_hit or '无'}")
        archived = bool(dir_hit and csv_hit)

    if archived:
        print("[ARCHIVED] 目标周期已成功归档，本次跳过")
        return 0
    print("[NOT_ARCHIVED] 目标周期未归档，执行采集")
    return 1


if __name__ == "__main__":
    sys.exit(main())
