"""출원인 이름 정규화 · 이름으로 국적 추정 — 그리기 직전에, 저장소를 고치지 않고.

왜 필요한가(실측 2026-11-29, 특허 49,703건)
  · 30,268건(61%)이 출원인 국적 미상이라 매트릭스의 '기타'로 묶였다. 그중 93%가
    중국 공보(office=CN)의 영문 이름이고 나머지는 일본 공보(가나·한자)다. 두 공보는
    원본에 국적 칸이 없어 서지상세 조회(patent_origin)로는 영영 못 채운다.
  · 같은 회사가 표기별로 쪼개진다. LG에너지솔루션(632, KR) /
    エルジー エナジー ソリューション リミテッド(169, 미상) / LG NEW ENERGY LTD.(143, 미상),
    TDK株式会社 / TDK CORPORATION / TDK Corporation 처럼.

무엇을 하나 — 국적을 **모르는 건에만**, 아래 순서로 처음 걸리는 규칙 하나를 쓴다.
  0. 별칭표: 큐레이션 출원인(patent_config.APPLICANTS)·정규화 별칭(ALIAS_RAW)·
     가나 표기(KANA_ALIASES)에 걸리면 그 이름과 국적. ('이름 맞추기'로 함께 센다)
  1. 이름 맞추기: 법인 표기·공백·기호를 뗀 열쇠가 국적을 아는 이름과 같고, 그
     이름들의 국적이 80% 이상 한쪽이면 그 국적.
  2. 일본 법인 표기(株式会社·有限会社·国立大学法人 …, 로마자 KABUSHIKI KAISHA) → JP.
  3. 한자만으로 된 이름: 臺灣·台北 … → TW, 香港 → HK, 韓国 → KR, 중국 지명·국가기관
     → CN, 有限責任公司(대륙에만 있는 법인 형태) → CN.
  4. 중국 공보의 영문 이름에 중국 지명·기관명 → CN, TAIWAN·TAIPEI·HSINCHU … → TW,
     HONG KONG → HK (같은 이름에 대륙 지명이 함께 있으면 대륙 캠퍼스·법인이라 CN).
  5. 중국 공보의 영문 이름에 병음 낱말(표준 음절표로 2음절 이상, 5자 이상) → CN.

규칙 3·4·5 를 'office=CN'·'한자만' 같은 조건에 묶는 이유: 이름에 든 근거가 그
공보에서만 강하다. 미국 공보의 'SHANGHAI' 는 중국 기업일 가능성이 높지만, 그걸
쓰는 순간 '공개국으로 국적을 메우지 않는다'는 원칙(originNote)과 경계가 흐려진다.
여기 규칙은 **이름 안에 든 근거**(법인 형태·지명·표기 체계)만 쓴다 — 공개국은
어느 규칙에서도 국적의 근거가 아니고, 규칙을 적용할 범위를 좁히는 데만 쓴다.

서지상세로 확인된 국적은 항상 이긴다(이 모듈은 aCountry 가 빈 항목만 건드린다).

실측(2026-11-29, gh-pages 의 49,703건으로 빌드)
  미상 30,268건(61%) → 1,717건(3.5%). 규칙별로 채운 건수:
    지명·기관명 23,216 · 병음 1,823 · 이름 맞추기 1,557 · 일본 법인 1,341 ·
    별칭 567 · 한자 47. 표기 합치기로 출원인 16,600 → 16,091곳.
  정확도 — 국적을 **이미 아는** 항목에 같은 규칙을 걸어 맞는지 쟀다(_audit 가
  빌드마다 다시 재서 화면에 싣는다):
    이름 맞추기 2,366/2,393 (98.9%; 틀린 것은 GE Aviation Systems 영국·미국 법인처럼
      법인 표기만 다른 동명 계열사 — 실제 적용 때는 두 나라 표가 갈려 80% 문턱에 걸린다)
    지명·기관명 643/643 · 병음 183/183 · 일본 법인 15/15 (모두 중국·일본 공보 안에서)
  병음 규칙은 정답 표본이 작아(183건) 공보를 가리지 않고도 걸어 봤다(국적 아는
  라틴 이름 전부, 대부분 비중국): 시제품 방식에 해당하는 것 59% → 일본어 로마자
  거르기 75% → 금지어까지 94%. 남은 오답은 미국·캐나다 공보의 중국계 개인 이름이다.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

import patent_config as pcfg

# ── 정규화 별칭(한/영 이름을 대표명으로) ─────────────────────────
# (대표명, 국적 ISO2, [별칭 키...]) — 키는 name_key() 를 거친 꼴로 적는다.
# 원래 site_render 에 있던 표다. 그쪽(_canon_assignee, applicant 칸이 없던 옛
# 자료)과 이쪽(표기 합치기)이 같은 표를 보게 여기로 옮겼다.
ALIAS_RAW = [
    ("삼성전자", "KR", ["삼성전자", "samsungelectronics", "samsungelec"]),
    ("삼성SDI", "KR", ["삼성sdi", "samsungsdi"]),
    ("삼성전기", "KR", ["삼성전기", "samsungelectromechanics"]),
    ("삼성디스플레이", "KR", ["삼성디스플레이", "samsungdisplay"]),
    ("SK하이닉스", "KR", ["sk하이닉스", "skhynix"]),
    ("SK온", "KR", ["sk온", "skon"]),
    ("LG에너지솔루션", "KR", ["lg에너지솔루션", "lgenergysolution",
                         # 중국 법인명 'LG新能源'의 영문 표기. 중국 공보에만 나온다.
                         "lgnewenergy"]),
    ("LG전자", "KR", ["lg전자", "lgelectronics"]),
    ("LG화학", "KR", ["lg화학", "lgchem"]),
    ("LG디스플레이", "KR", ["lg디스플레이", "lgdisplay"]),
    ("LG이노텍", "KR", ["lg이노텍", "lginnotek"]),
    ("현대자동차", "KR", ["현대자동차", "hyundaimotor", "hyundaimotorcompany"]),
    ("기아", "KR", ["기아", "기아자동차", "kia", "kiamotors"]),
    ("현대모비스", "KR", ["현대모비스", "hyundaimobis"]),
    # 2023년 HD현대일렉트릭으로 사명 변경 — 큐레이션 대표명과 맞춘다.
    ("HD현대일렉트릭", "KR", ["현대일렉트릭", "hyundaielectric",
                           # 국내 공보의 음역 표기(2026-12-07 수집분에서 따로 잡혔다)
                           "에이치디현대일렉트릭"]),
    # 해외 출원인의 국내 공보 음역 표기 — 큐레이션 대표명으로 합친다.
    ("NuScale", "US", ["뉴스케일파워엘엘씨", "뉴스케일파워"]),
    ("한국전력공사", "KR", ["한국전력공사", "한국전력", "kepco", "koreaelectricpower"]),
    ("한국수력원자력", "KR", ["한국수력원자력", "khnp", "koreahydronuclearpower"]),
    ("한국전기연구원", "KR", ["한국전기연구원", "keri"]),
    ("한국에너지기술연구원", "KR", ["한국에너지기술연구원", "kier"]),
    ("한국전자통신연구원", "KR", ["한국전자통신연구원", "etri"]),
    ("한국원자력연구원", "KR", ["한국원자력연구원", "koreaatomicenergyresearchinstitute"]),
    ("LS일렉트릭", "KR", ["ls일렉트릭", "lselectric"]),
    ("LS전선", "KR", ["ls전선", "lscable", "lscns"]),
    ("효성중공업", "KR", ["효성중공업", "hyosungheavyindustries"]),
    ("두산에너빌리티", "KR", ["두산에너빌리티", "doosanenerbility", "두산중공업", "doosanheavyindustries"]),
    ("포스코", "KR", ["포스코", "posco", "포스코홀딩스"]),
    ("한화솔루션", "KR", ["한화솔루션", "hanwhasolutions"]),
    ("Qualcomm", "US", ["qualcomm"]),
    ("Intel", "US", ["intel"]),
    ("Micron", "US", ["micron", "microntechnology"]),
    ("Applied Materials", "US", ["appliedmaterials"]),
    ("General Electric", "US", ["generalelectric"]),
    ("Tesla", "US", ["tesla"]),
    ("Google", "US", ["google"]),
    ("Apple", "US", ["apple"]),
    ("Westinghouse", "US", ["westinghouse", "westinghouseelectric"]),
    # 가나 별칭(KANA_ALIASES)의 대표명은 영문 표기도 함께 적는다. 가나만 적으면 대표명
    # 'IBM' 이 새로 생길 뿐 'International Business Machines Corporation' 과는 합쳐지지
    # 않는다(2026-12-26 검토: 두 줄로 갈려 있었다).
    ("IBM", "US", ["ibm", "internationalbusinessmachines"]),
    ("TSMC", "TW", ["tsmc", "taiwansemiconductormanufacturing"]),
    ("Delta Electronics", "TW", ["deltaelectronics", "台達電子工業"]),
    ("Siemens", "DE", ["siemens"]),
    ("Bosch", "DE", ["bosch", "robertbosch"]),
    ("Panasonic", "JP", ["panasonic"]),
    ("Toyota", "JP", ["toyota", "toyotamotor"]),
    ("Sony", "JP", ["sony"]),
    ("TDK", "JP", ["tdk"]),
    ("DENSO", "JP", ["denso", "デンソー"]),
    ("CATL", "CN", ["catl", "contemporaryamperextechnology", "寧徳時代新能源科技"]),
    ("BYD", "CN", ["byd"]),
]

# ── 일본 공보의 가나 표기 ────────────────────────────────────────
# 외국 회사는 일본 공보에 소리대로 옮긴 가나로 실린다. 영문과 글자가 하나도 겹치지
# 않아 열쇠 맞추기로는 못 붙인다 → 손으로 적는다. 실제 자료(2026-11-29)에 나온
# 표기만 적었다(괄호 안은 그때의 건수). 키는 name_key() 를 거친 꼴이다.
KANA_ALIASES = [
    ("LG에너지솔루션", "KR", ["エルジーエナジーソリューション"]),            # 169
    ("삼성전기", "KR", ["サムソンエレクトロメカニックス"]),                 # 13
    ("LG이노텍", "KR", ["エルジーイノテック"]),                             # 9
    ("LS일렉트릭", "KR", ["エルエスエレクトリック"]),                       # 2
    ("Siemens Energy", "DE", [                                              # 10
        "シーメンスエナジーグローバルゲゼルシャフトミットベシュレンクテルハフツング"
        "ウントコンパニーコマンディートゲゼルシャフト"]),
    ("Hitachi Energy", "JP", ["ヒタチエナジー"]),                           # 9
    ("GE Vernova", "US", ["ジーイーベルノバテクノロジー"]),                 # 6
    ("NKT", "DK", ["エヌケーティーエイチブイケーブルズエービー"]),          # 3
    ("Fluence Energy", "US", ["フルエンスエナジー"]),                       # 11
    ("Tesla", "US", ["テスラ"]),                                            # 5
    ("Texas Instruments", "US", ["テキサスインスツルメンツ"]),              # 4
    ("Westinghouse", "US", ["ウェスティングハウスエレクトリック"]),         # 4
    ("NuScale", "US", ["ニュースケールパワー"]),                            # 3
    ("Vertiv", "US", ["バーティブ"]),                                       # 3
    ("Applied Materials", "US", ["アプライドマテリアルズ"]),                # 3
    ("IBM", "US", ["インターナショナルビジネスマシーンズ"]),                # 3
    ("TerraPower", "US", ["テラパワー"]),                                   # 2
    # 한국 기업은 일본 공보에 '…株式会社' 로 실리기도 한다 → 별칭이 없으면 규칙 2 가
    # 일본으로 읽는다(2026-12-26 검토: 아래 넷, 9건이 JP 로 잡혀 있었다).
    ("삼성SDI", "KR", ["三星エスディアイ"]),                                # 2
    ("삼성전자", "KR", ["三星電子"]),                                       # 3
    ("현대자동차", "KR", ["現代自動車"]),                                   # 3
    ("SK하이닉스", "KR", ["エスケーハイニックス"]),                         # 1
]

# ── 법인 표기 ────────────────────────────────────────────────────
# 열쇠를 만들 때 떼는 것. 라틴 문자 쪽은 **끝에 붙은 낱말**만 뗀다 — 'COMPANY'·
# 'HOLDINGS' 가 이름 한가운데 있으면 이름의 일부다.
_LATIN_LEGAL = {
    "co", "ltd", "limited", "inc", "incorporated", "corp", "corporation", "company",
    "llc", "plc", "gmbh", "ag", "kg", "sa", "nv", "bv", "ab", "oy", "oyj", "as",
    "spa", "srl", "sas", "se", "kk", "lp", "llp", "pte", "pty", "bhd", "sdn",
    "kabushiki", "kaisha", "holdings",
}
# 한자·가나·한글 법인 표기 — 어디에 있든 뗀다(株式会社デンソー / デンソー株式会社).
_CJK_LEGAL = re.compile(
    r"股份有限公司|有限責任公司|有限责任公司|有限公司|株式会社|有限会社|合同会社|"
    r"合資会社|合名会社|주식회사|유한회사|\(주\)|㈜|（株）|\(株\)|"
    r"カンパニー|リミテッド|コーポレーション|コーポレイション|インコーポレイテッド|"
    r"インコーポレーテッド|"
    r"エルエルシー|ゲーエムベーハー|アクチエンゲゼルシャフト|アクチェンゲゼルシャフト")

# 일본 공보는 JIS 에 없는 글자를 ▲…▼ 로 감싸 적는다. 안에 든 것은 두 종류다:
#   · 읽기(가나)   股▲ふん▼ = 股份, 深▲セン▼ = 深圳 — 글자 자리에 소리를 적었다
#   · 비슷한 글자  三峡国▲際▼ = 国际, 股▲分▼ = 股份 — 다른 자형을 빌려 적었다
# 읽기는 아는 것만 원래 글자로 돌리고, 모르는 것은 표시만 걷는다(지어내지 않는다).
_MARK_READING = {
    "ふん": "份", "フン": "份", "分": "份",
    "せん": "圳", "セン": "圳",
    "わん": "璜", "もう": "峁", "リ": "鋰", "け": "氪",
    "シー": "矽", "夕": "矽",
}
_MARK = re.compile(r"▲([^▲▼]{1,6})▼")


def clean_name(s: str) -> str:
    """일본 공보의 ▲▼ 표기를 걷어낸다. 旺▲夕▼科技股▲分▼有限公司 → 旺矽科技股份有限公司."""
    if not s or "▲" not in s:
        return s or ""
    out = _MARK.sub(lambda m: _MARK_READING.get(m.group(1), m.group(1)), s)
    return out.replace("▲", "").replace("▼", "")


_SEP = re.compile(r"[\s.,()（）\[\]·・･\-‐－_/&'’\"“”:;!?、，。]+")


def name_key(s: str) -> str:
    """표기만 다른 이름을 한데 모으는 열쇠.

    소문자화 → 한자·가나 법인 표기 제거 → 낱말로 쪼개 끝의 라틴 법인 표기 제거 →
    공백·기호를 뗀다. 전각 영숫자(ＴＤＫ)는 NFKC 로 반각이 된다.
    """
    s = unicodedata.normalize("NFKC", clean_name(s or "")).lower()
    s = _CJK_LEGAL.sub(" ", s)
    toks = [t for t in _SEP.split(s) if t]
    # 'co., ltd.' 가 'co' 'ltd' 로 쪼개진 뒤 끝에서부터 뗀다. 이름이 통째로
    # 사라지면(이름이 'Company' 뿐인 경우) 떼지 않는다.
    while len(toks) > 1 and toks[-1] in _LATIN_LEGAL:
        toks.pop()
    return "".join(toks)


# ── 별칭 열쇠 → (대표명, 지역, 국기) ─────────────────────────────
def _alias_table() -> dict[str, tuple[str, str, str]]:
    # 큐레이션 출원인이 가장 우선이다. 대표명이 같으면 지역·국기도 그쪽 것을 쓰고
    # (화면의 다른 자리 — 총계·랭킹 — 와 이름·국기가 맞게), 같은 열쇠면 그쪽 표기로 합친다.
    cur = {a["name"]: (a["name"], a["region"], a["flag"]) for a in pcfg.APPLICANTS}
    out: dict[str, tuple[str, str, str]] = {}
    for canon, cc, keys in ALIAS_RAW + KANA_ALIASES:
        hit = cur.get(canon) or (canon, pcfg.region_of(cc), pcfg.flag_of(cc))
        out[name_key(canon)] = hit
        for k in keys:
            out[name_key(k)] = hit
    for a in pcfg.APPLICANTS:
        qs = [a["q"]] if isinstance(a["q"], str) else list(a["q"])
        for k in [a["name"], *qs]:
            out[name_key(k)] = cur[a["name"]]
    out.pop("", None)
    return out


ALIASES = _alias_table()


# ── 규칙 2: 일본 법인 표기 ───────────────────────────────────────
_JP_LEGAL = re.compile(
    r"株式会社|有限会社|合同会社|合資会社|合名会社|国立大学法人|公立大学法人|学校法人|"
    r"一般財団法人|公益財団法人|一般社団法人|公益社団法人|国立研究開発法人|"
    r"独立行政法人|地方独立行政法人|社会福祉法人|医療法人|特定非営利活動法人|"
    r"\bkabushiki\s+kaisha\b|\byugen\s+kaisha\b|\bgodo\s+kaisha\b", re.I)
# 일본 법인 표기가 붙어 있어도 일본 기업이라고 하지 않을 이름. 일본 공보는 한국의
# '주식회사'도 株式会社 로 옮겨 적는다(三星エスディアイ株式会社 = 삼성SDI,
# 現代自動車株式会社 = 현대자동차). 아는 것은 별칭표가 먼저 잡고, 여기서는 '일본으로
# 단정하지 않는다'만 한다 — 三星 은 일본 회사(三星ダイヤモンド工業)에도 있어 한국이라고도
# 못 한다. 틀리게 채우느니 미상으로 둔다.
_JP_LEGAL_NOT = re.compile(
    r"三星|現代自動車|現代モービス|起亜|エルジー|エスケー|サムスン|サムソン|ヒョンダイ|"
    r"ヒュンダイ|ポスコ|ハンファ|斗山|韓国|韓國")

# ── 규칙 3: 한자만으로 된 이름 ───────────────────────────────────
_HAN = r"㐀-䶿一-鿿豈-﫿"
_HAN_ONLY = re.compile(rf"^[{_HAN}々〇\s()（）・]+$")
_HAN_TW = re.compile(r"臺灣|台湾|台灣|臺湾")
# 도시 이름은 기관 표기(有限公司·大学 …)가 함께 있을 때만 근거로 쓴다. 高雄(다카오)·
# 新竹 은 일본 사람 이름에도 있다 — 일본 공보에는 개인 출원인이 '山田 高雄' 처럼 실린다.
_HAN_TW_CITY = re.compile(r"台北|臺北|新竹|台中|臺中|高雄|台南|臺南|桃園")
_HAN_HK = re.compile(r"香港")
_HAN_KR = re.compile(r"韓国|韓國|大韓民国")
# 성·직할시·주요 도시와 국가 기관. 일본 공보는 일본 자형(広東·電網·蘇州)으로
# 적으므로 두 자형을 다 둔다.
_HAN_CN = re.compile(
    # 中華 는 넣지 않는다 — 中華電信·中華汽車 처럼 대만 이름에 더 흔하다(대륙은 中国).
    r"中国|中國|人民共和国|国家|国網|国网|國網|南方電網|南方电网|"
    r"北京|天津|上海|重慶|重庆|河北|山西|遼寧|辽宁|吉林|黒龍江|黑龙江|江蘇|江苏|浙江|"
    r"安徽|福建|江西|山東|山东|河南|湖北|湖南|広東|广东|廣東|海南|四川|貴州|贵州|"
    r"雲南|云南|陝西|陕西|甘粛|甘肃|青海|内蒙古|広西|广西|廣西|西蔵|西藏|寧夏|宁夏|"
    r"新疆|深圳|広州|广州|廣州|杭州|南京|武漢|武汉|成都|西安|蘇州|苏州|厦門|厦门|"
    r"寧波|宁波|青島|青岛|合肥|長沙|长沙|鄭州|郑州|済南|济南|大連|大连|瀋陽|沈阳|"
    r"無錫|无锡|常州|佛山|東莞|东莞|珠海|昆明|貴陽|贵阳|南寧|南宁|寧徳|宁德|"
    r"哈爾浜|哈尔滨|長春|长春|太原|石家荘|石家庄|蘭州|兰州|烏魯木斉|乌鲁木齐|"
    # 華電(화뎬)은 앞이 中 이면 中華電信(대만 중화전신)의 가운데 토막이다.
    r"天合|長江|长江|三峡|大唐|華能|华能|(?<!中)華電|(?<!中)华电|国電|国电|西電|西电")
_HAN_CN_ONLY_FORM = re.compile(r"有限責任公司|有限责任公司")
_HAN_ORG = re.compile(r"有限公司|股份|研究院|大学|大學")

# ── 규칙 4: 중국 공보의 영문 이름 ────────────────────────────────
_CN_PLACES = """
beijing tianjin shanghai chongqing hebei shanxi shaanxi liaoning jilin heilongjiang
jiangsu zhejiang anhui fujian jiangxi shandong henan hubei hunan guangdong hainan
sichuan guizhou yunnan gansu qinghai guangxi ningxia xinjiang tibet xizang
shenzhen guangzhou hangzhou nanjing wuhan chengdu xian xi'an suzhou xiamen ningbo
qingdao hefei changsha zhengzhou jinan dalian shenyang wuxi changzhou foshan
dongguan zhuhai kunming guiyang nanning harbin changchun taiyuan shijiazhuang
lanzhou urumqi hohhot yinchuan xining lhasa nanchang fuzhou haikou sanya
baoding tangshan handan langfang qinhuangdao zhangjiakou cangzhou xingtai
yantai weifang zibo linyi jining weihai rizhao dongying taian liaocheng dezhou
binzhou heze zaozhuang nantong yangzhou xuzhou yancheng huaian lianyungang
taizhou zhenjiang suqian kunshan changshu jiangyin zhangjiagang yixing
wenzhou jiaxing huzhou shaoxing jinhua quzhou zhoushan lishui yiwu cixi
wuhu bengbu huainan maanshan ma'anshan huaibei tongling anqing huangshan chuzhou
fuyang suzhou luan lu'an bozhou chizhou xuancheng quanzhou zhangzhou putian
sanming nanping longyan ningde ganzhou jiujiang pingxiang xinyu yingtan
shangrao jian ji'an yichun luoyang kaifeng xinxiang anyang pingdingshan
nanyang xuchang zhoukou zhumadian xinyang jiaozuo puyang luohe sanmenxia
yichang xiangyang shiyan jingzhou huangshi xiaogan ezhou jingmen xianning
huanggang zhuzhou xiangtan hengyang yueyang changde chenzhou yiyang loudi
shaoyang huaihua zhangjiajie shantou jiangmen zhanjiang maoming zhaoqing
huizhou meizhou shanwei heyuan yangjiang qingyuan zhongshan chaozhou jieyang
yunfu shaoguan liuzhou guilin wuzhou beihai qinzhou yulin baise hechi
mianyang deyang yibin luzhou nanchong leshan zigong panzhihua suining
neijiang dazhou guangan guang'an meishan yaan ya'an ziyang zunyi anshun
liupanshui qujing yuxi dali lijiang xishuangbanna baoji xianyang weinan
hanzhong ankang shangluo yanan yan'an tongchuan jiayuguan jinchang tianshui
wuwei zhangye pingliang jiuquan qingyang dingxi longnan karamay turpan hami
kashgar korla shihezi baotou ordos chifeng tongliao wuhai bayannur ulanqab
hulunbuir anshan fushun benxi dandong jinzhou yingkou fuxin liaoyang panjin
tieling chaoyang huludao siping liaoyuan tonghua baishan songyuan baicheng
yanbian qiqihar daqing jixi hegang shuangyashan yichun jiamusi qitaihe
mudanjiang heihe suihua datong yangquan changzhi jincheng shuozhou jinzhong
yuncheng xinzhou linfen lvliang luliang yinchuan shizuishan wuzhong guyuan
zhongwei haidong golmud tsinghua peking zhongguancun pudong binhai
lingang xiong'an xiongan yangtze
"""
# 지명이 아닌 중국 기관·기업의 영문 표기. 낱말 하나로는 다른 뜻이 있을 수 있는
# 것(GRID, POWER)은 넣지 않고 어구로만 적는다.
_CN_ORGS = """
sinopec petrochina cnooc cnnc cgn spic huaneng datang huadian guodian
powerchina sgcc csg nari crrc chint sungrow goldwind mingyang
tbea xuji pinggao hollysys sieyuan zte huawei xiaomi byd catl gotion
svolt calb sunwoda desay geely chery saic faw gac dongfeng changan
baic jac nio xpeng leapmotor zeekr lixiang tsinghua sinochem sinosteel
chinalco baosteel ansteel shougang cosco comac avic casic casc cetc norinco
hohai pla cas chn pipechina sinohydro cnpc cssc csic crcc crec cccc cscec cnpe
scegc
"""
_CN_PHRASES = [
    "state grid", "china ", " china", "chinese academy", "people's republic",
    "southern power grid", "power supply bureau", "power supply company",
    "electric power research institute", "three gorges", "yellow river",
    "pearl river", "inner mongolia", "north china", "south china", "east china",
    "northeast china", "northwest china", "southwest china", "central china",
    "state power investment", "state nuclear power", "national petroleum pipeline",
    "sun yat-sen", "northwestern polytechnical", "central south university",
    "northwest a&f", "northeast petroleum", "southwest petroleum",
    "southwest university of science and technology",
    # 영어 낱말(mobile)을 병음 근거에서 빼면서 미상으로 떨어진 중국 기업. 'vivo' 낱말
    # 하나로는 못 쓴다 — 브라질 통신사 Vivo 도 있다.
    "vivo mobile communication",
]
_TW_WORDS = """
taiwan taipei hsinchu taichung tainan kaohsiung keelung chungli
pingtung hualien taitung chiayi miaoli yunlin nantou
"""
# 대만식(웨이드-자일스) 철자와 대만에만 있는 지명만 둔다. 병음 철자가 대륙
# 지명과 같은 것(CHANGHUA·TAOYUAN·YILAN)은 뺐다 — 실측으로
# NEW CHANGHUA HUASHU BROADCAST(저장성 新昌) 가 대만으로 잡혔다.
_TW_PHRASES = ["national tsing hua",
               "national cheng kung", "national taiwan", "national yang ming",
               "national chiao tung", "national central university",
               # 대만 기관인데 이름이 대륙 쪽 근거에 걸리는 것(검토 2026-12-26).
               # 국립중산대는 'sun yat-sen'(광저우 중산대) 어구에, 조양과기대는 지명
               # chaoyang(랴오닝 차오양)에, 국립창화사범대·국립정치대는 병음 규칙에
               # 걸려 CN 이 됐다. 'national'·학교 이름까지 붙여 적어 대륙 쪽과 가른다.
               "national sun yat-sen", "national changhua", "national chengchi",
               "chaoyang university of technology"]
# 이름 **전체**가 이것일 때만 대만으로 본다(열쇠로 비교 — 법인 표기·기호는 뺀다).
# 예전에는 어구로 두었는데, 대륙에도 '○○ INDUSTRIAL TECHNOLOGY RESEARCH INSTITUTE' 가
# 많다(지금 자료에 세 곳). 이름에 성·시 지명이 없으면 대만으로 잡혔다 — 실측:
# CHINA COAL INDUSTRIAL TECHNOLOGY RESEARCH INSTITUTE CO., LTD. → TW.
_TW_EXACT = {"industrialtechnologyresearchinstitute",
             "industrialtechnologyresearchinstituteitri"}
_HK_PHRASES = ["hong kong"]
# 중국 지명과 철자가 같은 외국 기관(실측: 싱가포르 난양공대가 NANYANG 으로 걸렸다).
_NOT_CN = {"nanyang technological": "SG"}
_MO_PHRASES = ["macau", "macao"]

_CN_TOKENS = set(_CN_PLACES.split()) | set(_CN_ORGS.split())
_TW_TOKENS = set(_TW_WORDS.split())
_TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?")

# ── 규칙 5: 병음 ─────────────────────────────────────────────────
# 표준 병음 음절표(성조 없이). 성모+운모를 조합해 만들면 표에 없는 음절(pe·ter·
# ring …)까지 생겨 pipeline·center·metering 같은 영어 낱말이 병음으로 쪼개진다
# — 시제품이 그랬다. 그래서 실제로 쓰이는 음절만 나열한다.
# 감탄사·어기사로만 쓰이는 음절(o·e·ê·yo·lo·ne·me·ei·m·n·ng·hm)은 뺐다. 회사
# 이름에 거의 안 나오는데, 넣으면 영어 낱말(machine = ma·chi·ne)이 쪼개진다.
_PINYIN = """
a ai an ang ao er ou
ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu
pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pu
ma mai man mang mao mei men meng mi mian miao mie min ming miu mo mou mu
fa fan fang fei fen feng fo fou fu
da dai dan dang dao de deng di dian diao die ding diu dong dou du duan dui dun duo
ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun tuo
na nai nan nang nao nei nen neng ni nian niang niao nie nin ning niu nong nu nuan nuo nv nve nue
la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu long lou lu luan lun luo lv lve lue
ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo
ka kai kan kang kao ke ken keng kong kou ku kua kuai kuan kuang kui kun kuo
ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo
ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun
qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun
xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun
zha zhai zhan zhang zhao zhe zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo
cha chai chan chang chao che chen cheng chi chong chou chu chuai chuan chuang chui chun chuo
sha shai shan shang shao she shen sheng shi shou shu shua shuai shuan shuang shui shun shuo
ran rang rao re ren reng ri rong rou ru ruan rui run ruo
za zai zan zang zao ze zei zen zeng zi zong zou zu zuan zui zun zuo
ca cai can cang cao ce cen ceng ci cong cou cu cuan cui cun cuo
sa sai san sang sao se sen seng si song sou su suan sui sun suo
ya yan yang yao ye yi yin ying yong you yu yuan yue yun
wa wai wan wang wei wen weng wo wu
"""
PINYIN = frozenset(_PINYIN.split())
_PY_MAXLEN = max(map(len, PINYIN))

# 병음 음절로 깔끔하게 쪼개지는 영어·외래 낱말. 병음의 근거로 치지 않는다.
#
# 실측(2026-11-29): 국적을 아는 **비중국** 이름 전부에 규칙 5 를 걸어 보고, 병음으로
# 읽힌 낱말을 사람이 골랐다(첫 묶음).
# 검토(2026-12-26): 그 표본에 없던 영어 낱말이 그대로 근거로 쓰이고 있었다 —
# mobile(mo·bi·le)·mining(mi·ning)·future(fu·tu·re)·defence 하나만으로 CN 이 된 이름이
# 13건, 캐나다 원전 회사 CANDU ENERGY INC.(can·du, 6건)도 중국으로 잡혀 있었다.
# 영어 낱말 목록(SCOWL 의 흔한 낱말)에서 병음으로 쪼개지는 것을 기계로 뽑은 뒤,
# 기관 이름에 나올 만한 것을 사람이 골라 둘째 묶음에 넣었다.
# 넣지 않은 것: 중국 이름으로도 흔한 꼴(liming 黎明·jinxing 金星·hexing·boxing 博兴·
# hailing·fuming·keying …). 이런 낱말을 막으면 진짜 중국 이름이 미상으로 떨어진다.
# 대만 회사 이름은 병음과 구조가 같아 일반 규칙으로는 못 가른다 — 아는 것만 막는다.
# 셋째 묶음은 일본어 성·이름·지명이다. 박의 경계가 병음 겹모음(ao·uo)처럼 보여
# 일본어 판별(romaji_like)을 빠져나가고 병음으로도 쪼개진다: na·gao, ka·zuo, ao·ya·ma.
# '…oka' 는 꼴로 거르고(_JP_OKA), 꼴이 중국 이름과 같은 것만 여기 낱말로 적는다.
_PY_STOP = frozenset("""
change changes human humans panda banana cabana machine machines tango mango
defense channing manitou delaware reliance sanayi fabian catalunya aachen
duran aresia quaze asian heidi modula sandia beier bakelite maria dipaola
fariba pierre senva nadishan remote guide
yuasa sansha nanya quanta senao wentai kutai

candu linde leica titan genie dubai milan yemen candela caiman manila mandala
panama tonga penang
balance chance cheque citizen danger decade defence desire future house
language nature piece police range release route secure share woman women
antique career chase cheer courier dance disease fence guidance leisure
licence license linkage mature mileage mobile module molecule mouse palace
polite shade shake sheer silver warehouse
cabin cache capacitance cashier chandelier chili chute diligence facade
foliage foreman lance latitude leakage lease linen liner miner miniature niche
ranger retina rouge safari salvage seaside siren silverware tuner
laminate outage acetate antigen bitumen dipole kaolin shale silica silicate
manga karaoke mocha academia
banning bending binding canning dating dining foaming gaining gaming guiding
handing hunting laminating landing leaning limiting lining machining mailing
mining mixing modeling naming paying pending piping regulating generating
riding routing ruling running sailing sanding sending shading shaping shining
tailing tiling timing tubing tuning waiting waxing

aoyama aoshima naoshima nagao takao nakao miyao kaoru naoya naomi
masao tadao sadao kazuo yasuo haruo teruo takuo
""".split())

# 다른 나라의 법인 표기 — 붙어 있으면 병음 규칙을 쓰지 않는다.
#   · 유럽(AG·GmbH·S.A. …): 독일어·이탈리아어 낱말이 병음 음절로 쪼개지는 일이 잦다
#     (BAYERISCHE MOTOREN WERKE AG 의 경우).
#   · 북미·영연방(INC.·LLC·L.P.·PLC·PTE·PTY·BHD): 대륙 기업은 'CO., LTD.'·'CORPORATION'·
#     'GROUP' 을 쓰고 이 표기는 거의 쓰지 않는다. 실측(2026-12-26) 병음 규칙으로 채운
#     2,945건 중 이 표기는 7건뿐이었고 그중 6건이 CANDU ENERGY INC.(캐나다)였다.
_FOREIGN_FORMS = re.compile(
    r"(?:^|[\s,.(])(?:ag|gmbh|kg|kgaa|se|s\.?a\.?|s\.?a\.?s\.?|s\.?p\.?a\.?|s\.?r\.?l\.?|"
    r"b\.?v\.?|n\.?v\.?|a/?s|ab|oy|oyj|aps|sarl|s\.?l\.?|ltda|a\.?\s?s\.?|"
    r"aktiengesellschaft|gesellschaft|"
    r"inc|incorporated|l\.?l\.?c|l\.?p|plc|pte|pty|bhd|sdn)(?=$|[\s,.)])", re.I)
# 나라를 직접 말하는 낱말이 있으면 병음 규칙은 비킨다(그 나라 이름이 근거다).
_FOREIGN_HINT = re.compile(
    r"\b(korea|korean|japan|japanese|nippon|kabushiki|kaisha|germany|german|"
    r"america|american|usa|france|french|italia|italy|espana|spain|india|"
    r"singapore|australia|canada|israel|sweden|swiss|switzerland|netherlands|"
    r"dutch|denmark|danish|norway|finland|austria|belgium|britain|british|"
    r"england|thailand|thai|vietnam|malaysia|indonesia|philippines|brazil|"
    r"mexico|russia|turkey|saudi|emirates|"
    # 한국 대학 산학협력단의 영문 표기(…COOPERATION FOUNDATION HANYANG UNIVERSITY)
    r"industry-academic|industry\s+academic|industry-university|"
    r"cooperation\s+foundation|r&db)\b", re.I)


def pinyin_split(word: str) -> list[str] | None:
    """word 를 표준 병음 음절로만 빈틈없이 쪼갠다. 안 되면 None.

    음절이 적게 나오는 쪼개기를 고른다(긴 음절 우선) — 'xian' 을 'xi'+'an' 보다
    한 음절로 보는 쪽이 자연스럽다. 판정은 '쪼개지느냐'라 어느 쪽이든 같다.
    """
    w = word.lower()
    n = len(w)
    best: list[list[str] | None] = [None] * (n + 1)
    best[0] = []
    for i in range(n):
        if best[i] is None:
            continue
        for j in range(min(n, i + _PY_MAXLEN), i, -1):
            syl = w[i:j]
            if syl in PINYIN:
                cand = best[i] + [syl]
                if best[j] is None or len(cand) < len(best[j]):
                    best[j] = cand
    return best[n]


# 일본어 로마자 — 규칙 5 의 가장 큰 오탐원이었다(실측: SUBARU 17·KUBOTA 18·SUMIDA·
# YUASA·DAIFUKU·MORITA·KURITA …, 모두 병음 음절로 쪼개진다). 일본어는 '자음+모음'
# 박(mora)과 ㄴ받침(n)뿐이라, 병음에만 있는 것(ng 끝소리, ao·ia·ie·iu·ua·uo·ue·ou
# 겹모음)이 없고 그 박으로만 빈틈없이 쪼개지면 일본어로 읽힐 수 있는 낱말로 본다.
# 대가: 그렇게 읽히는 중국 낱말(FUDAN·YUNDA·JIMEI·KAIDE …)도 함께 빠진다.
# 실측으로 중국 공보 미상분에서 105건이 이 때문에 미상으로 남는다 — 틀리게
# 채우느니 모른다고 두는 쪽을 골랐다.
_ROMAJI = frozenset("""
a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no
ha hi fu he ho ma mi mu me mo ya yu yo ra ri ru re ro wa
ga gi gu ge go za ji zu ze zo da de do ba bi bu be bo pa pi pu pe po
""".split())
_PINYIN_ONLY = re.compile(r"ng|ao|ia|ie|iu|ua|uo|ue|ou")
# 겹모음처럼 보이지만 일본어에서는 박의 경계인 꼴. 岡(-oka)이 붙은 성·지명이 그렇다:
# ta·ka·o·ka, fu·ku·o·ka, shi·zu·o·ka — 'ao'·'uo' 가 들어 있어 위 규칙이 일본어가
# 아니라고 했고, 병음으로도 쪼개져(ta·kao·ka) 중국으로 잡혔다(검토 2026-12-26:
# 국적을 일본으로 아는 KATAOKA CORPORATION 이 이 규칙으로는 CN 이었다).
# 병음 이름이 '…oka' 로 끝나려면 끝 음절이 ka(卡)여야 해서 거의 없다. 실측으로
# 병음 규칙이 채운 2,924건 중 이 꼴은 0건 — 잃는 것이 없다.
# 꼴로 못 거르는 것(-ao 로 끝나는 NAGAO·TAKAO, 이름 KAZUO·MASAO)은 중국 이름
# (JINMAO·HAITAO)과 생김새가 같아 _PY_STOP 에 낱말로 적는다.
_JP_OKA = re.compile(r"[aiueo]oka$")


def _mora_split(w: str) -> bool:
    """일본어 박(자음+모음, 홀로 선 모음, ㄴ받침)으로만 빈틈없이 쪼개지는가."""
    n = len(w)
    ok = [False] * (n + 1)
    ok[0] = True
    for i in range(n):
        if not ok[i]:
            continue
        for j in range(i + 1, min(n, i + 3) + 1):
            if w[i:j] in _ROMAJI:
                ok[j] = True
        if w[i] == "n" and (i + 1 == n or w[i + 1] not in "aiueoy"):
            ok[i + 1] = True
    return ok[n]


def romaji_like(word: str) -> bool:
    """병음에만 있는 소리가 없고 일본어 박으로만 쪼개지면 True."""
    w = word.lower()
    if _JP_OKA.search(w) and "ng" not in w:
        return _mora_split(w)
    if _PINYIN_ONLY.search(w):
        return False
    return _mora_split(w)


def pinyin_words(name: str) -> list[str]:
    """이름에서 병음으로 읽히는 낱말(5자 이상, 2음절 이상, 금지어·일본어 아님)."""
    out = []
    for raw in _TOKEN.findall((name or "").lower()):
        for w in raw.split("'"):
            if len(w) < 5 or w in _PY_STOP or romaji_like(w):
                continue
            syl = pinyin_split(w)
            # 낱말 가운데의 홀로 선 'a' 는 병음 이름에 거의 없다(阿 는 맨 앞에 온다).
            # 영어 -ea- 낱말이 이 꼴로 쪼개진다: heating = he·a·ting, leading = le·a·ding,
            # sealing·reading·healing·seating … 낱말마다 막지 않고 꼴로 거른다.
            if syl and len(syl) >= 2 and "a" not in syl[1:]:
                out.append(w)
    return out


def _latin(name: str) -> bool:
    return bool(name) and not re.search(rf"[{_HAN}぀-ヿ가-힣]", name)


def _tokens(name: str) -> set[str]:
    toks = set()
    for t in _TOKEN.findall(name.lower()):
        toks.add(t)
        toks.add(t.replace("'", ""))
    return toks


def _cn_en(name: str) -> str:
    """규칙 4 — 영문 이름 안의 지명·기관명. 'CN'·'TW'·'HK'·'MO' 또는 ''."""
    low = " " + name.lower() + " "
    for phrase, cc in _NOT_CN.items():
        if phrase in low:
            return cc
    toks = _tokens(name)
    cn = bool(toks & _CN_TOKENS) or any(p in low for p in _CN_PHRASES)
    tw_hits = [p for p in _TW_PHRASES if p in low]
    tw = bool(toks & _TW_TOKENS) or bool(tw_hits) or name_key(name) in _TW_EXACT
    hk = any(p in low for p in _HK_PHRASES)
    mo = any(p in low for p in _MO_PHRASES)
    if tw:
        # 'Republic of China'·'China Steel' 처럼 대만 이름에도 CHINA 가 들어간다.
        # 대만 지명이 있으면 대만으로 보되, 대륙 **지명**이 함께 있으면(현지 법인)
        # 판단하지 않는다. 대만 어구 자체에 든 낱말(CHAOYANG UNIVERSITY OF TECHNOLOGY
        # 의 chaoyang)은 대륙 지명으로 세지 않는다 — 어구를 지운 나머지에서 찾는다.
        rest = low
        for p in tw_hits:
            rest = rest.replace(p, " ")
        return "" if _tokens(rest) & (set(_CN_PLACES.split()) - {"tsinghua"}) else "TW"
    # 홍콩·마카오 이름에 대륙 지명이 함께 있으면 대륙 캠퍼스·법인이다
    # (THE CHINESE UNIVERSITY OF HONG KONG, SHENZHEN).
    if hk or mo:
        if toks & set(_CN_PLACES.split()):
            return "CN"
        return "HK" if hk else "MO"
    return "CN" if cn else ""


def _cn_han(name: str) -> str:
    """규칙 3 — 한자만으로 된 이름."""
    if _HAN_TW.search(name):
        return "TW"
    if _HAN_HK.search(name):
        return "CN" if _HAN_CN.search(name.replace("香港", "")) else "HK"
    if _HAN_KR.search(name):
        return "KR"
    if not _HAN_ORG.search(name):
        return ""          # 개인 이름(温毅·甲斐 尚任)·지자체(秋田県)는 손대지 않는다
    if _HAN_TW_CITY.search(name):
        return "TW"
    if _HAN_CN.search(name) or _HAN_CN_ONLY_FORM.search(name):
        return "CN"
    # 股份有限公司·研究院·大学 만으로는 대륙·대만·일본(대학)이 갈리지 않는다
    # (亞福儲能股份有限公司 은 대만, 山東大学 은 대륙, 早稲田大学 은 일본).
    return ""


# 이 낱말로만 된 이름은 나라마다 따로 있다(NORTHEASTERN UNIVERSITY 는 보스턴에도
# 선양(东北大学)에도 있다). 실측: 중국 공보의 NORTHEASTERN UNIVERSITY 27건이 미국
# 공보에서 확인된 보스턴 쪽 국적(US)을 받아 갔다 → 이런 이름은 열쇠로 맞추지도,
# 합치지도 않는다.
_GENERIC = frozenset("""
university universities institute institution college school academy of the and
for in at science sciences technology technologies technological polytechnic
national state central north south east west northern southern eastern western
northeast northeastern northwest northwestern southeast southeastern southwest
southwestern research normal engineering agricultural medical industrial
international city
""".split())


def generic(name: str) -> bool:
    """방위·'대학'·'과학기술' 같은 낱말로만 된 이름인가."""
    toks = [t for t in re.split(r"[^a-z]+", (name or "").lower()) if t]
    toks = [t for t in toks if t not in _LATIN_LEGAL]
    return bool(toks) and all(t in _GENERIC for t in toks)


RULES = ("alias", "match", "jp_legal", "han", "cn_place", "pinyin")


def guess(name: str, office: str, votes: dict | None = None) -> tuple[str, str]:
    """이름 하나의 국적 추정 → (ISO2, 규칙). 못 정하면 ('', '').

    votes: name_key → Counter(ISO2/지역) — 국적을 아는 이름들이 낸 표.
    """
    name = clean_name(name or "")
    if not name:
        return "", ""
    key = name_key(name)
    if key in ALIASES:
        return ALIASES[key][1], "alias"
    if votes and key in votes and not generic(name):
        c = votes[key]
        top, n = c.most_common(1)[0]
        if n >= 0.8 * sum(c.values()):
            return top, "match"
    if _JP_LEGAL.search(name) and not _JP_LEGAL_NOT.search(name):
        return "JP", "jp_legal"
    if _HAN_ONLY.match(name):
        cc = _cn_han(name)
        if cc:
            return cc, "han"
    if office == "CN" and _latin(name):
        cc = _cn_en(name)
        if cc:
            return cc, "cn_place"
        if not _FOREIGN_FORMS.search(name) and not _FOREIGN_HINT.search(name) \
                and pinyin_words(name):
            return "CN", "pinyin"
    return "", ""


def _readable(name: str) -> int:
    """라틴·한글만으로 된 표기면 1, 가나·한자가 섞였으면 0."""
    return 0 if re.search(rf"[{_HAN}\u3040-\u30ff]", name) else 1


def _flag_for(region: str, flags: Counter | None) -> str:
    if flags:
        return flags.most_common(1)[0][0]
    return pcfg.flag_of(region)


def apply(items: list[dict]) -> dict:
    """특허 항목(aName·aCountry·aFlag·office)을 제자리에서 고친다. 반환: 집계.

    1) ▲▼ 걷기  2) 별칭·열쇠로 표기 합치기  3) 국적 모르는 건에만 추정.
    서지상세·수집기가 준 국적(aCountry 가 이미 찬 것)은 건드리지 않는다 — 다만
    이름 표기는 합친다(같은 회사가 두 줄로 보이는 것은 국적과 무관한 문제다).
    """
    for it in items:
        if it.get("aName"):
            it["aName"] = clean_name(it["aName"])

    # 국적을 아는 이름들의 표 — 열쇠별 지역 표와 (지역별) 국기 표.
    votes: dict[str, Counter] = defaultdict(Counter)
    flags: dict[tuple[str, str], Counter] = defaultdict(Counter)
    spell_all: dict[str, Counter] = defaultdict(Counter)
    for it in items:
        nm = it.get("aName") or ""
        if not nm:
            continue
        k = name_key(nm)
        if not k:
            continue
        spell_all[k][nm] += 1
        if it.get("aCountry"):
            votes[k][it["aCountry"]] += 1
            flags[(k, it["aCountry"])][it.get("aFlag") or ""] += 1

    audit = _audit(items, votes)

    # 합친 이름의 표기: 가장 많이 쓰인 것. 단 라틴·한글 표기를 일본·중국 문자
    # 표기보다 앞세운다(TDK株式会社 81 · TDK CORPORATION 50 → 후자). 화면을 읽는
    # 사람에게 가나·간체는 같은 회사로 알아보기 어렵다. 동률이면 먼저 나온 것.
    display = {k: max(c, key=lambda nm: (_readable(nm), c[nm])) for k, c in spell_all.items()}

    stats = Counter()
    guessed_names: set[str] = set()
    by_rule_names: dict[str, set] = defaultdict(set)
    for it in items:
        nm = it.get("aName") or ""
        if not nm:
            continue
        k = name_key(nm)
        known = it.get("aCountry") or ""
        # ── 표기 합치기 ──
        if k in ALIASES:
            canon, region, flag = ALIASES[k]
            # 국적을 아는데 별칭표와 다르면(동명이사·현지 법인) 합치지 않는다.
            if not known or known == region:
                it["aName"] = canon
        elif len(spell_all[k]) > 1 and not generic(nm):
            # 같은 열쇠 안에서 국적이 갈리면(80% 미만) 다른 회사일 수 있어 합치지 않는다.
            c = votes.get(k)
            top = c.most_common(1)[0] if c else None
            agree = (not c) or top[1] >= 0.8 * sum(c.values())
            if agree and (not known or not c or known == top[0]):
                it["aName"] = display[k]
        # ── 국적 추정 ──
        if known:
            continue
        cc, rule = guess(nm, it.get("office") or "", votes)
        if not cc:
            stats["unknown"] += 1
            continue
        region = pcfg.region_of(cc)
        if rule == "alias":
            flag = ALIASES[k][2]
        elif rule == "match":
            flag = _flag_for(region, flags.get((k, cc)))
        else:
            flag = pcfg.flag_of(cc)
        it["aCountry"] = region
        it["country"] = region
        it["aFlag"] = flag
        stats[rule] += 1
        guessed_names.add(it["aName"])
        by_rule_names[rule].add(it["aName"])
    stats["names"] = len(guessed_names)
    out = dict(stats)
    out["namesByRule"] = {r: len(v) for r, v in by_rule_names.items()}
    out["audit"] = audit
    return out


def _audit(items: list[dict], votes: dict[str, Counter]) -> dict[str, list[int]]:
    """규칙별 정확도 — 국적을 **이미 아는** 항목에 규칙을 걸어 맞는지 센다.

    반환: {규칙: [맞음, 걸림]}. 빌드마다 다시 재므로 아카이브가 자라도 화면의
    숫자가 낡지 않는다. 이름 맞추기는 자기 표기를 표에서 빼고 잰다 — 빼지 않으면
    자기 자신과 맞춰 보는 셈이라 언제나 맞는다(실측 98.4%, 빼고 잰 값).
    한계: 국적을 아는 항목은 대개 미국·유럽 공보에도 낸 곳이라, 중국 공보에만
    낸 곳(추정 대상의 대부분)과 성격이 다를 수 있다. 정답이 있는 표본이 이것뿐이다.
    """
    mine: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for it in items:
        if it.get("aCountry") and it.get("aName"):
            mine[(name_key(it["aName"]), it["aName"])][it["aCountry"]] += 1
    out: dict[str, list[int]] = {}
    for it in items:
        nm, known = it.get("aName") or "", it.get("aCountry") or ""
        if not nm or not known:
            continue
        k = name_key(nm)
        rest = votes.get(k, Counter()) - mine[(k, nm)]
        cc, rule = guess(nm, it.get("office") or "", {k: rest} if rest else {})
        if not rule:
            continue
        tally = out.setdefault(rule, [0, 0])
        tally[1] += 1
        if pcfg.region_of(cc) == known:
            tally[0] += 1
    return out
