"""비어 있는 뉴스 날짜 칸 하나를 사후에 채운다 (수동 · 한 번).

계기: 2026-11-28 수집이 열한 카테고리 전부 HTTP 503 으로 실패해 그날 칸이 비었다.
probe_backfill.py 로 확인한 결과, Google News 검색의 after:/before: 연산자가 과거
구간을 돌려주고 그 무렵 발행분 중 아카이브에 없는 것이 221건 있었다(원시 건수).

어떻게 채우나 — 새 규칙을 만들지 않고 매일 수집의 부품을 그대로 쓴다.
  · 수집: news_source._live_collect 에 날짜 연산자와 발행일 필터만 끼운다.
    카테고리당 상한(PER_CATEGORY_LIMIT)·유사 기사 제거는 평소와 같다.
  · 대상 발행일: 그 칸의 전날 ~ 당일(KST). 실측으로 하루 칸에는 전날 절반 +
    당일 절반의 발행분이 담긴다(11-27 칸: 11-26 발행 48 · 11-27 발행 52).
  · 병합: news_archive.merge_today. 앞뒤 날짜에 이미 있는 제목·URL·비슷한 기사는
    거기서 한 번 더 걸러진다.
  · 표시: 그 칸에 backfill 기록을 남긴다. 그날 아침의 검색 순위가 아니라 사후의
    순위로 고른 재구성이므로, 나중에 구분할 수 있어야 한다.

안전장치
  · 이미 있는 칸은 덮어쓰지 않는다(그러면 멀쩡한 날을 재구성본으로 바꾼다).
  · 오늘·미래 날짜는 받지 않는다(그건 평소 수집이 할 일이다).
  · BACKFILL_APPLY 가 '1' 이 아니면 미리보기만 하고 아무것도 쓰지 않는다.

환경변수
  BACKFILL_DAY    채울 칸 (YYYY-MM-DD)
  BACKFILL_APPLY  '1' 이면 NEWS_PREV_DIR/data 에 그 칸을 쓴다
  NEWS_PREV_DIR   배포본을 풀어 둔 폴더 (기본 _prev) — 이어서
                  'build_site.py --collect none' 이 이 폴더로 사이트를 다시 짓는다
"""
from __future__ import annotations

import collections
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import news_archive
import news_config as cfg
import news_source as ns

KST = timezone(timedelta(hours=9))


def _kst_day(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).astimezone(KST).date().isoformat()
    except ValueError:
        return ""


def window(day: date) -> tuple[str, str, str]:
    """(발행일 하한, 상한, 질의 연산자). 연산자는 배타 경계라 하루씩 넓힌다 —
    넓게 받고 발행일로 다시 거른다(실측: 연산자 경계가 느슨해 구간 밖도 섞여 온다)."""
    lo, hi = day - timedelta(days=1), day
    op = f"after:{lo - timedelta(days=1)} before:{hi + timedelta(days=1)}"
    return lo.isoformat(), hi.isoformat(), op


def build_day(day: date, days: dict[str, dict]) -> tuple[dict, int]:
    """그 칸을 만든다. days 를 고친다(호출자가 저장 여부를 정한다)."""
    lo, hi, op = window(day)
    # 이미 아카이브에 있는 제목을 미리 넣어 두면 상한 자리를 차지하지 않는다.
    seen = {ns._norm_key(a.get("title", "")) for d in days.values()
            for a in d.get("articles", [])}
    near = [ns._bigrams(a.get("title", "")) for k, d in days.items()
            if abs((date.fromisoformat(k) - day).days) <= news_archive.DEDUP_WINDOW_DAYS
            for a in d.get("articles", [])]

    def accept(it: dict) -> bool:
        return lo <= _kst_day(it.get("published")) <= hi

    print(f"질의 연산자 {op} · 대상 발행일 {lo}~{hi} (KST)")
    fresh = ns._live_collect(query_suffix=op, accept=accept, seen=seen, kept_bg=near)
    key = day.isoformat()
    _, added = news_archive.merge_today(days, key, fresh, mock=False)
    days[key]["backfill"] = {
        "at": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "why": "당일 수집 실패(HTTP 503)로 비어 사후 보충",
        "how": f"Google News 검색 {op} · 발행일 {lo}~{hi} · 평소와 같은 상한·중복 제거",
    }
    return days[key], added


def main() -> int:
    day = date.fromisoformat(os.environ["BACKFILL_DAY"])
    apply = os.getenv("BACKFILL_APPLY") == "1"
    prev = Path(os.getenv("NEWS_PREV_DIR", "_prev"))
    today_kst = datetime.now(KST).date()

    if day >= today_kst:
        print(f"::error::{day} 는 오늘이거나 미래다 — 평소 수집이 할 일이다")
        return 1
    days = news_archive.load_days(prev)
    if not days:
        print(f"::error::{prev} 에서 아카이브를 읽지 못했다")
        return 1
    if day.isoformat() in days:
        n = len(days[day.isoformat()].get("articles", []))
        print(f"::error::{day} 칸이 이미 있다({n}건) — 덮어쓰지 않는다")
        return 1

    print(f"{'적용' if apply else '미리보기'} · 채울 칸 {day} · 기존 아카이브 {len(days)}일")
    try:
        d, added = build_day(day, days)
    except ns.CollectFailed as e:
        print(f"::error::수집 실패 — {e}")
        return 1

    arts = d["articles"]
    by_cat = collections.Counter(a.get("category") for a in arts)
    by_pub = collections.Counter(_kst_day(a.get("published")) for a in arts)
    names = {c["key"]: f"{c['emoji']} {c['name']}" for c in cfg.CATEGORIES}
    print(f"\n{day} 칸: {added}건")
    print("  발행일:", dict(sorted(by_pub.items())))
    for k, n in by_cat.most_common():
        print(f"  {names.get(k, k)}: {n}")
    print()
    for a in sorted(arts, key=lambda a: (a.get("category", ""), a.get("published", "")))[:200]:
        print(f"  [{a.get('category')}] {_kst_day(a.get('published'))} "
              f"{a.get('title', '')[:70]} — {a.get('source', '')}")

    if added == 0:
        print("::error::채울 기사가 없다 — 쓰지 않는다")
        return 1
    if not apply:
        print("\n미리보기다. 아무것도 쓰지 않았다 (적용하려면 apply 를 켠다).")
        return 0

    out = news_archive._data_dir(prev) / f"{day.isoformat()}.json"
    out.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n썼다 → {out} ({added}건). 이어서 사이트를 다시 짓는다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
