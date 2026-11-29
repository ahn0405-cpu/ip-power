# ⚡ IP-Power 플랫폼 — 전력 이슈 뉴스·특허 인텔리전스

전력 이슈 **뉴스는 매일**, **특허는 매주** 자동 수집해 누적 아카이브하는 정적 웹사이트입니다.
운영: 지식재산처 전기통신심사국 전기심사과.

- **뉴스**: Google 뉴스 RSS(키 불필요) · **특허**: KIPRISplus 공식 API(`KIPRIS_KEY`).
- **완전 자동**: GitHub Actions 가 수집 → 빌드 → GitHub Pages(`gh-pages`)로 배포합니다.
  서술형 브리핑은 매일 아침 Claude Routine 이 쓰고, 중계 워크플로가 반영합니다.
- **의존성 없음**: 순수 파이썬 표준 라이브러리로만 동작합니다.

> 본 사이트는 이슈 **아카이브용**이며 특정 투자·정책 판단을 권유하지 않습니다.
> 뉴스 제목·요약·링크는 각 언론사 원문, 특허는 Google Patents·Espacenet 원문으로 연결됩니다.

## 화면
`index.html` 한 장짜리 앱입니다. 백엔드 없이 브라우저에서 검색·필터·정렬합니다.

| 탭 | 내용 |
|---|---|
| 🏠 홈 | 서술형 브리핑(뉴스 매일·특허 매주) · 트렌드 · 출원인×분야 매트릭스 · 해외 출원인의 국내 공개 |
| 📰 뉴스 | 전 기간 검색·카테고리·기간 필터 |
| 📄 특허 | 목록 / 📊 통계(랭킹·국적·공개국) |
| 🤝 경쟁·활용 | 분야별 경쟁 구도(분야 지도) · 공급자 · 국유특허 · 공공 창구 안내 |

- 첫 화면은 최근분과 홈 패널용 가벼운 사본만 담습니다. 나머지 목록(`data/feed/*-rest.json`)은
  홈 밖으로 갈 때 받습니다 — 홈 방문 전송량 약 0.8 MB(gzip).
- 필터·뷰 상태가 URL 해시에 반영돼 링크로 공유할 수 있습니다. 라이트/다크 자동, 모바일 대응.

## 분류
- **뉴스 11개**: 전력수급·전력난 · 송·변전·전력망 · 원전·SMR · 재생에너지 · 데이터센터·AI 전력 ·
  반도체 클러스터·메가프로젝트 · 전기요금·정책 · 전력설비·산업 · 전기차·충전 인프라 ·
  전력거래·가상발전소 · 전력망 통신·보안
- **특허 6개(전력 6대 분야)**: CPC **Y04S**(스마트그리드)의 5개 갈래 + 원전·SMR(Y02E 30)
  — 발전·송배전 지원(Y04S10) · 수용가·배전 말단(Y04S20) · 수송(전기차)(Y04S30) ·
  통신·정보기술(Y04S40) · 시장·거래(Y04S50) · 원전·SMR
- 편집: `news_config.py` / `patent_config.py` 의 `CATEGORIES`.

## 구성
| 파일 | 역할 |
|------|------|
| `news_config.py` / `patent_config.py` | 분류·검색어·경로·수집 설정 |
| `news_source.py` | Google 뉴스 RSS 수집(일시 장애는 재시도) |
| `patent_source_kipris.py` | KIPRISplus 국내 공보 수집 · CPC 보강 · 키 없을 때 MOCK |
| `patent_source_foreign.py` | KIPRISplus 해외 공보(US·EP·JP·CN) |
| `patent_origin.py` | 출원인 국적 보강(서지상세 조회, 매일 조금씩 누적) |
| `applicant_origin.py` | 출원인 표기 합치기 · 원본에 국적 칸이 없는 중국·일본 공보 출원인의 국적을 이름(법인 표기·지명·병음)으로 추정 |
| `kipris_rate.py` | KIPRIS 초당 호출 천장(75회/초) + 차단기(연속 실패 시 그날 호출 중단) |
| `news_archive.py` / `patent_archive.py` / `brief_archive.py` | 뉴스(일)·특허(주)·브리핑 누적 |
| `insights.py` / `ip_guide.py` | 트렌드 계산 / 경쟁·활용 탭의 사람이 관리하는 문구·링크 |
| `site_render.py` | 단일 페이지 앱 렌더 |
| `build_site.py` | 수집 → 누적 → 사이트 생성, 실행 건강 기록(`build_health.json`) |
| `health_gate.py` | 배포 뒤 실행 점검 — 덜 찼으면 실행을 실패로 표시(GitHub 실패 메일) |
| `backfill_news.py` | 수집이 통째로 빠진 날 사후 보충(미리보기 → 적용) |
| `selftest.py` | 네트워크 없이 도는 검사 |

| 워크플로 | 언제 |
|---|---|
| `daily-power-news.yml` | 매일 08:19 KST + 13:37 KST(예비) — 뉴스 수집 · 국적 보강 · 배포 · 점검 |
| `weekly-power-patents.yml` | 매주 월 08:20 KST — 특허 수집 · 배포 · 점검 |
| `relay-brief.yml` | Routine 이 `claude/**` 에 푸시하면 브리핑을 main 으로 옮기고 배포를 부른다 |
| `rebuild-only.yml` | 수집 없이 재배포(수동) |
| `backfill-news.yml` | 빠진 뉴스 날짜 보충(수동) |
| `probe-kipris.yml` · `probe-links.yml` · `probe-backfill.yml` | 진단용(수동) |

GitHub 예약 실행은 몇 시간씩 늦게 뜨는 일이 잦습니다(실측 4~7시간). 아침 배포를 실제로
깨우는 것은 Routine 의 푸시 → 중계 → 배포이고, 예약 두 개는 그것이 실패한 날의 예비입니다.

## 로컬 미리보기
```bash
python build_site.py                               # 뉴스+특허 수집 후 site/ 생성
NEWS_MOCK=on PATENT_MOCK=on python build_site.py   # 네트워크·키 없이 샘플로
```
개별 수집: `--collect news` / `--collect patents` / `--collect none`(재빌드만).
나머지 목록까지 보려면 `site/` 를 로컬 서버로 엽니다(`python -m http.server -d site`).

## GitHub Pages (최초 1회)
1. Actions 탭에서 워크플로를 한 번 수동 실행 → `gh-pages` 생성.
2. Settings → Pages → Source 를 **Deploy from a branch → `gh-pages` / `(root)`** 로 지정.
3. `https://<계정>.github.io/<저장소이름>/` 에서 열립니다(주소는 저장소 이름을 따라갑니다).

> 워크플로는 실행마다 `gh-pages`에서 뉴스·특허 아카이브를 모두 복원한 뒤 자기 담당분만 더해
> 사이트 전체를 다시 만듭니다. 같은 concurrency 그룹이라 배포가 서로 겹치지 않습니다.

## 특허 수집 기간
- **1회 조회 범위**: 수집 시점 기준 **최근 90일 공개분**(`PATENT_LOOKBACK_DAYS`).
- **누적**: 매주 조회해 아카이브에 없는 것만 더합니다 → 공개일 범위는 시간이 갈수록 넓어집니다.
- **주별 파일명(`data/patents/YYYY-MM-DD.json`)은 '수집한 주'**이며 공개일과 다릅니다.
  화면은 실제 공개일 범위를 따로 표시합니다.
- 그룹축은 **출원인 국적**이며, 특허가 공개된 **특허청(office)** 과는 다릅니다.
- 출원인 국적은 미국·유럽 공보의 서지상세에서 읽습니다. 중국·일본 공보는 원본에 국적 칸이
  없어 **이름에 든 근거**(일본 법인 표기·중국 지명·병음 표기·국적을 아는 같은 이름)로
  추정하고, 화면 안내문에 추정한 곳 수와 잰 정확도를 밝힙니다(`applicant_origin.py`).

## 설정
- 수집 시각: 각 워크플로의 `cron`(UTC = KST−9). 정시(0분)는 피합니다 — 예약이 누락되기 쉽습니다.
- 건수·주기 등: 워크플로 env 의 `NEWS_*` / `PATENT_*` / `KIPRIS_*`.
