"""오늘 실행이 제 할 일을 다 했는지 — 워크플로의 마지막 단계가 부른다.

build_site.py 가 남긴 build_health.json 을 읽어, 덜 찬 것이 있으면 실행을
**실패로 표시**한다(종료코드 1). 배포가 끝난 뒤에 부르므로 사이트는 이미
갱신돼 있다 — 실패 표시는 '사이트가 죽었다' 가 아니라 '자료가 덜 찼다' 는 뜻이다.

왜 실패로 떨어뜨리나. 이 저장소에는 알림 수단이 없다(텔레그램도 없고 비밀값을
더 두고 싶지도 않다). GitHub 은 예약 워크플로가 실패하면 소유자에게 기본으로
메일을 보낸다 — 새 비밀값 없이 쓸 수 있는 유일한 알림 경로다.

이것을 만든 사고 두 가지:
  · 2026-11-28 — 뉴스 열한 카테고리가 전부 HTTP 503 으로 실패해 그날 뉴스가
    통째로 비었는데, 빌드는 일부러 살아남았고 워크플로는 success 로 끝났다.
  · 2026-09-14·21 — 주간 특허 실행에서 해외 KIPRIS 가 전 호출 실패해 해외 0건이
    두 주 동안 이어졌는데, 역시 success 였다.
수집이 실패해도 사이트를 짓는 선택은 옳았지만, 그 대가로 요란한 실패가 조용한
실패가 됐다. 이 단계가 그 소리를 되돌린다.

워크플로 두 곳(daily·weekly)이 같은 판정을 쓰도록 파일로 뺐다. YAML 에 복사해
두면 한쪽만 고쳐지는 날이 온다.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def problems(h: dict) -> list[str]:
    """건강 기록에서 사람이 알아야 할 문제를 문장으로 뽑는다. 없으면 빈 목록.

    ok 가 **False 일 때만** 문제로 본다. None 은 '이번 실행이 그 일을 맡지 않았다'
    는 뜻이다(주간 특허 실행은 뉴스를 모으지 않는다) — 그것을 문제로 세면 매주
    거짓 경보가 나고, 거짓 경보가 잦은 알림은 곧 아무도 안 본다.
    """
    out: list[str] = []
    news = h.get("news", {})
    if news.get("ok") is False:
        out.append(f"뉴스 수집 실패 — {news.get('why', '')}"
                   " (사이트는 기존 아카이브로 배포됨)")
    b = h.get("brief", {})
    if b.get("ok") is False:
        out.append(f"서술형 브리핑이 {b.get('lag_days')}일 뒤처짐"
                   f" (브리핑 {b.get('date')} · 최신 뉴스 {h.get('news_latest')})"
                   " — Claude Routine 이 멈췄는지 확인")
    p = h.get("patent_brief", {})
    if p.get("ok") is False:
        out.append(f"특허 브리핑이 {p.get('lag_days')}일 뒤처짐 (주차 {p.get('week')})")
    k = h.get("kipris", {})
    if k.get("ok") is False:
        out.append(f"KIPRIS {k.get('note', '')}")
    return out


def main(path: str = "build_health.json") -> int:
    f = Path(path)
    if not f.is_file():
        # 기록이 없다는 것은 빌드가 중간에 죽었다는 뜻이고, 그러면 빌드 단계가
        # 이미 실패로 끝나 알림이 간다. 여기서 한 번 더 실패시키지 않는다.
        print("::warning::build_health.json 이 없습니다 (빌드가 중간에 멈췄을 수 있습니다)")
        return 0
    h = json.loads(f.read_text(encoding="utf-8"))
    print(json.dumps(h, ensure_ascii=False, indent=2))
    lines = problems(h)

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    b = h.get("brief", {})
    if not lines:
        text = ("## ✅ 오늘 실행 정상\n\n"
                f"- 최신 뉴스 {h.get('news_latest')}\n"
                f"- 브리핑 {b.get('date')} (지연 {b.get('lag_days')}일)\n")
    else:
        text = ("## ⚠️ 오늘 실행이 덜 찼습니다\n\n"
                + "".join(f"- {t}\n" for t in lines)
                + "\n사이트 자체는 정상 배포되었습니다.\n")
    if summary:
        Path(summary).write_text(text, encoding="utf-8")

    if not lines:
        print("오늘 실행 정상")
        return 0
    for t in lines:
        print(f"::error::{t}")
    return 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
