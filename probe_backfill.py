"""빠진 뉴스 날짜를 다시 채울 수 있는지 확인한다 (읽기 전용 — 아카이브를 쓰지 않는다).

계기: 2026-11-28 수집이 열한 카테고리 전부 HTTP 503 으로 실패해 그날 칸이 비었다.

하루 칸은 '수집한 날' 기준이고, 실측으로 전날 절반 + 당일 절반의 발행분이 담긴다
(11-27 칸: 11-26 발행 48 · 11-27 발행 52). 그래서 '다시 수집' 의 실제 물음은
**그 무렵 발행됐는데 아카이브 어디에도 없는 기사를 지금 받을 수 있는가** 이다.

평소 질의는 최신순이라 지금 돌리면 오늘 기사만 나온다. Google News 검색은
after:/before: 날짜 연산자를 받는다 — 그것으로 과거 구간이 실제로 돌아오는지,
그중 아카이브에 없는 것이 몇 건인지 센다. 평소 질의(날짜 연산자 없음)를 같이
돌려 대조군으로 쓴다: 연산자가 무시된다면 두 결과의 발행일 분포가 같게 나온다.

환경변수
  BACKFILL_DAY     비어 있는 칸 (기본 2026-11-28)
  NEWS_PREV_DIR    배포본을 풀어 둔 폴더 (기본 _prev)
"""
from __future__ import annotations

import collections
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import news_config as cfg
import news_source as ns

KST = timezone(timedelta(hours=9))


def _kst_day(iso: str | None) -> str:
    if not iso:
        return "없음"
    try:
        return datetime.fromisoformat(iso).astimezone(KST).date().isoformat()
    except ValueError:
        return "파싱불가"


def main() -> int:
    day = date.fromisoformat(os.getenv("BACKFILL_DAY", "2026-11-28"))
    prev = Path(os.getenv("NEWS_PREV_DIR", "_prev")) / cfg.DATA_SUBDIR
    # 그 칸에 들어갔을 발행일 구간: 전날 ~ 당일 (KST)
    lo, hi = day - timedelta(days=1), day
    after, before = lo - timedelta(days=1), hi + timedelta(days=1)  # 연산자는 배타 경계

    # 아카이브에 이미 있는 제목 — 앞뒤 사흘 칸이면 겹칠 수 있는 범위를 다 덮는다
    have: set[str] = set()
    for k in range(-3, 4):
        f = prev / f"{(day + timedelta(days=k)).isoformat()}.json"
        if f.is_file():
            for a in json.loads(f.read_text(encoding="utf-8")).get("articles", []):
                have.add(ns._norm_key(a.get("title", "")))
    print(f"비어 있는 칸 {day} · 대상 발행일 {lo}~{hi} (KST)")
    print(f"질의 연산자 after:{after} before:{before}")
    print(f"앞뒤 사흘 칸에 이미 있는 제목 {len(have)}개\n")

    tot_new, tot_ctrl_in = 0, 0
    pub_all: collections.Counter = collections.Counter()
    rows = []
    for cat in cfg.CATEGORIES:
        base = " OR ".join(f'"{q}"' for q in cat["queries"])
        res = {}
        for label, q in (("날짜", f"({base}) after:{after} before:{before}"),
                         ("대조", base)):
            try:
                items = ns._parse_items(ns._fetch_rss(q))
            except Exception as e:                # noqa: BLE001
                res[label] = (None, f"{type(e).__name__}: {e}")
                continue
            res[label] = (items, "")
            time.sleep(1.0)                       # 소스에 부담 주지 않게 천천히

        items, err = res["날짜"]
        citems, cerr = res["대조"]
        if items is None:
            rows.append(f"  ! {cat['name']}: 날짜 질의 실패 — {err}")
            continue
        pubs = collections.Counter(_kst_day(i.get("published")) for i in items)
        inwin = [i for i in items if lo.isoformat() <= _kst_day(i.get("published")) <= hi.isoformat()]
        new = [i for i in inwin if ns._norm_key(i["title"]) not in have]
        ctrl_in = 0 if citems is None else sum(
            1 for i in citems if lo.isoformat() <= _kst_day(i.get("published")) <= hi.isoformat())
        pub_all.update(_kst_day(i.get("published")) for i in new)
        tot_new += len(new)
        tot_ctrl_in += ctrl_in
        rows.append(f"  · {cat['emoji']} {cat['name']}: 날짜질의 {len(items)}건 "
                    f"(구간 안 {len(inwin)} · 아카이브에 없음 {len(new)}) | "
                    f"대조(평소질의) 구간 안 {ctrl_in}건 | 발행일 {dict(sorted(pubs.items()))}")
        for i in new[:3]:
            rows.append(f"      예) {_kst_day(i.get('published'))} {i['title'][:60]}")
    print("\n".join(rows))
    print(f"\n합계: 아카이브에 없는 구간 내 기사 {tot_new}건 · 발행일 {dict(sorted(pub_all.items()))}")
    print(f"대조: 평소 질의로 지금 받은 것 중 구간 안 {tot_ctrl_in}건")
    print("\n판정:", "다시 채울 수 있다 (날짜 연산자가 과거 구간을 돌려준다)"
          if tot_new > 0 else "날짜 질의로도 새로 건질 기사가 없다")
    print("※ 카테고리당 상한(평소 14건)·유사 기사 제거는 적용하지 않은 원시 건수다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
