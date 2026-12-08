# 학군 탭 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 부동산 탭에 '학군' 칸을 추가해, 고른 지역 안에서 학군지로 꼽히는 읍·면·동을 막대 TOP 7과 정렬·검색되는 표 4개로 보여준다.

**Architecture:** 세움터(permits.py)와 같은 구조. 새 `school.py`가 학교알리미·나이스에서 받아 상태(`cache/school.json`)를 쌓고 `output()`으로 화면용 JSON을 만든다. 학업성취(학교별 화면 주소, 느림)는 `achieve.py`로 따로. GitHub Actions(`school.yml`)가 매주 받아 `school-data` 브랜치에 저장 → `build.py`/`server.py`가 가져간다. 화면은 새 `static/school.js`.

**Tech Stack:** Python 3.13 표준 라이브러리(+기존 defusedxml), unittest, 바닐라 JS + Chart.js 4(이미 로드됨).

**Spec:** `docs/superpowers/specs/2026-12-08-school-district-design.md`

## Global Constraints
- 새 pip 의존성 금지. 테스트는 `python -m unittest discover -s tests -q` (인터넷 없이 돌아야 함 — 모든 네트워크는 mock).
- 키는 `config.json`의 `schoolinfo_api_key`, `neis_api_key` / Actions에서는 env `SCHOOLINFO_API_KEY`, `NEIS_API_KEY`. 키를 출력·로그·커밋하지 않는다. `config.json` 커밋 금지.
- 커밋은 로컬만. **push·깃허브 Secrets 등록은 사용자가 "올려줘"라고 할 때만.**
- 파일 내려받기(법정동 코드 파일, 학교알리미 공개용데이터 파일)는 처음 한 번 사용자에게 파일명·출처·크기를 말하고 허락받은 뒤.
- 베리타스알파 등 언론 사이트는 자동으로 받지 않는다 (`data/snu_med.csv`는 사람이 입력).
- 학업성취 요청은 1초에 1건 이하.
- 화면 글은 쉬운 한국어. 하위 칸 버튼 이름 `학군`, `data-sub="school"`, 위치는 `미래전망` 다음.
- 동 = 법정동, 읍·면은 읍·면까지 (리 코드는 끝 2자리를 `00`으로 올림).
- 국영수 학원 = `ACA_INSTI_SC_NM == "학원"` and `REG_STTUS_NM == "개원"` and `REALM_SC_NM == "입시.검정 및 보습"`.
- 고학년 증감수 = 6학년 − 3학년.
- 특목·자사고 = 과학고(+영재학교) + 외국어고·국제고 + 자율형사립고.
- 학업성취 = 국·영·수 계열 과목 A 비율(학생 수 가중) → 같은 학교급(중/고) 전국 백분위 0~100 정수.
- 의대 = 의·치·한·수·약대 합계. 표 칸 이름 `의대(의치한수약)`.
- 막대 TOP 7. 구·군(동이 바로 아래인 곳)을 고르면 ① 학원 많은 지역 차트는 숨긴다.
- 일부만 받은 시군구는 차트·표에서 빼고 "받는 중" 안내.

## Review Focus
1. 같은 이름 학교가 여러 시·도에 있음(예: 중앙고) → 서울대·의대 입력이 엉뚱한 학교에 붙지 않아야 함 (Task 4 테스트).
2. 학원 상세주소에 괄호 동 이름이 없거나 행정동(예: 황금2동)·건물 이름만 있음 → 도로명주소의 읍·면, 그래도 없으면 시군구 합계에만 넣음 (Task 1 테스트).
3. 학교 법정동 코드가 리 단위 → 읍·면으로 올려 묶음 (Task 1 테스트).
4. 졸업생·학생 0명(분교·신설교) → 진학률·학업성취는 빈칸(None), 0으로 나누지 않음 (Task 2·3 테스트).
5. 구가 있는 시(수원시)·'강남11개구' 같은 묶음 지역을 고름 → 시는 아래 구 합산, 묶음은 "학군 자료는 시·군·구를 골라 주세요" 안내 (Task 6 브라우저 확인).

---

### Task 1: 법정동 이름표와 학원 → 동 묶기

**Files:**
- Create: `data/bjdong_names.csv` (형식: `code10,name` — 읍·면·동 단위(끝 2자리 00)만, 예 `2726010100,범어동`)
- Create: `tools/make_bjdong_names.py` (행정표준코드관리시스템 법정동코드 전체자료 txt → 위 csv. 폐지 코드 제외)
- Create: `school.py` (이 Task에서는 아래 함수만)
- Test: `tests/test_school.py`

**Interfaces:**
- Produces:
  - `school.dong_code(code10: str) -> str` — 리 코드면 끝 2자리를 `00`으로.
  - `school.load_dong_index() -> tuple[dict[tuple[str, str], str], dict[str, str]]` — `({(sgg5, 이름): code10}, {code10: 이름})`.
  - `school.dong_of_academy(rdnma: str, rdnda: str) -> str | None` — 상세주소 괄호 안 첫 이름 중 `동|가|읍|면`으로 끝나는 것을 그대로, 없으면 도로명주소의 읍·면 단어, 없으면 None.
  - `school.academy_counts(rows: list[dict], index) -> dict[str, dict[str, int]]` — `{sgg5: {code10 또는 "?": 학원 수}}`. 필터는 Global Constraints의 국영수 학원. 시군구는 `FA_RDNMA`의 시·도+시군구 이름을 `molit.load_codes()`로 역조회. 동 이름이 이름표에 없으면 숫자를 뺀 이름(행정동 `황금2동` → `황금동`)으로 한 번 더 찾고, 그래도 없으면 `"?"`.

- [ ] **Step 1: 법정동 코드 파일 받기 허락** — 사용자에게 "행정표준코드관리시스템(code.go.kr) 법정동코드 전체자료, 약 1~2MB zip"을 받아도 되는지 묻고, 허락 뒤 새 빈 폴더(스크래치)에 받는다.
- [ ] **Step 2: `tools/make_bjdong_names.py` 작성·실행** → `data/bjdong_names.csv` 생성. 확인: `2726010100,범어동`, `1168010600,대치동` 줄이 있다.
- [ ] **Step 3: 실패하는 테스트 작성** (`tests/test_school.py::DongTest`)

```python
def test_dong_code_rounds_ri(self):
    self.assertEqual(school.dong_code("4136025021"), "4136025000")   # 리 → 읍·면
    self.assertEqual(school.dong_code("2726010100"), "2726010100")

def test_academy_dong(self):
    f = school.dong_of_academy
    self.assertEqual(f("서울특별시 강남구 개포로82길 7", ", 5층 (대치동, 대아빌딩)"), "대치동")
    self.assertEqual(f("서울특별시 강남구 도산대로 1", "5층(신사동)"), "신사동")
    self.assertEqual(f("경기도 남양주시 화도읍 경춘로 1", "2층"), "화도읍")
    self.assertIsNone(f("서울특별시 강남구 테헤란로 1", "3층"))

def test_academy_counts_filters(self):
    rows = [aca("학원", "개원", "입시.검정 및 보습", "(대치동)"), aca("교습소", "개원", "입시.검정 및 보습", "(대치동)"),
            aca("학원", "휴원", "입시.검정 및 보습", "(대치동)"), aca("학원", "개원", "예능(대)", "(대치동)"),
            aca("학원", "개원", "입시.검정 및 보습", "3층"), aca("학원", "개원", "입시.검정 및 보습", "(대치2동)")]
    self.assertEqual(school.academy_counts(rows, INDEX), {"11680": {"1168010600": 2, "?": 1}})   # 대치2동 → 대치동
```
(`aca()`는 `ACA_INSTI_SC_NM, REG_STTUS_NM, REALM_SC_NM, FA_RDNMA="서울특별시 강남구 …", FA_RDNDA`를 채우는 도우미, `INDEX`는 대치동만 든 작은 표.)

- [ ] **Step 4: 실행해서 실패 확인** — `python -m unittest tests.test_school -v` → `AttributeError: module 'school' has no attribute …`
- [ ] **Step 5: 함수 구현** (`school.py`)
- [ ] **Step 6: 통과 확인** — 같은 명령 → OK
- [ ] **Step 7: 커밋** — `git add data/bjdong_names.csv tools/make_bjdong_names.py school.py tests/test_school.py && git commit -m "학군: 법정동 이름표, 학원 주소를 동으로 묶기"`

---

### Task 2: 학교알리미·나이스 받기와 상태 쌓기

**Files:**
- Modify: `school.py`
- Test: `tests/test_school.py`

**Interfaces:**
- Consumes: Task 1의 `dong_code`, `load_dong_index`, `academy_counts`.
- Produces:
  - `school.SI_URL = "https://www.schoolinfo.go.kr/openApi.do"`, `school.NEIS_URL = "https://open.neis.go.kr/hub/acaInsTiInfo"`, `CACHE = ROOT/"cache"/"school.json"`, `STATE_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/school-data/school_state.json"`, `VERSION = 1`.
  - `school._open(url: str) -> bytes` (3회 재시도, timeout 60, 실패 시 `Transient`).
  - `school.si_call(key: str, api_type: str, sgg5: str, knd: str, year: int | None = None) -> list[dict]` — `sidoCode`는 학교알리미 시·도 코드표(시·도 이름 → 코드, `전남광주=12` 등; 구현자가 API 제공목록의 sidoCode 목록으로 확정)로 바꾼다. `resultCode != "success"`이고 메시지에 "데이터가 존재하지 않습니다"면 `[]`.
  - `school.fetch_career(key, sgg5, year, knd) -> list[dict]` — 먼저 `apiType=52`; 전국 모든 시군구에서 빈 결과면 공개용데이터 파일(Task 2 Step 2에서 찾은 주소)로 대신. 반환 행에는 `SCHUL_CODE`, 졸업생 수, 과학고, 외고·국제고, 자사고 칸을 이 이름으로 맞춘다: `grad, sci, flang, auto`.
  - `school.update(keys: dict, state: dict | None, deadline_s: float = 1500) -> dict` — 시군구마다 학교(초·중·고 `apiType=0`)·학년별(초 `09`)·진로(중·고)를 받고 `state["sgg_done"][sgg5] = 받은 시각`; 30일 지난 시군구부터 다시. 학원은 시·도교육청 17곳(`B10 C10 D10 E10 F10 G10 H10 I10 J10 K10 M10 N10 P10 Q10 R10 S10 T10`, 통합 뒤 코드는 한 번 불러 확인)을 7일마다 전부 다시 받아 `state["academy"] = {"at": 시각, "by_sgg": academy_counts(...)}`.
  - 상태 모양: `{"version":1, "schools":{SCHUL_CODE:{name,knd,sgg,dong,fond,coedu,lat,lng}}, "grades":{code:{"y":연도,"s":[1~6학년],"per_class":x}}, "career":{code:{"y":연도,"grad","sci","flang","auto"}}, "academy":{...}, "achieve":{}, "sgg_done":{}, "errors":[], "updated_at":...}`
  - `school.load_cache()`, `save_cache(state)`, `mirror()`, `refresh_in_background(hours)` — permits.py와 같은 동작.

- [ ] **Step 1: 공개용데이터 진로 파일 주소 찾기** — 브라우저로 `https://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l2.do`에서 '졸업생의 진로 현황'(52) 내려받기 요청 주소·형식(CSV/엑셀)·칸 이름을 확인. 실제 파일을 받기 전에 사용자 허락(파일명·크기). 칸 이름을 `school.py` 상단 주석에 적는다.
- [ ] **Step 2: 실패하는 테스트 작성** (`StateTest`, `_open`을 mock)

```python
def test_grades_and_growth_kept(self):          # 학년별 6학년 150, 3학년 188 → 증감 -38은 output에서 계산 (여기선 저장만)
    st = run_update(si={"0": [SCHOOL_GN], "09": [GRADE_GN]}, career=[], neis=[])
    self.assertEqual(st["grades"]["S010000737"]["s"], [120, 140, 188, 154, 170, 150])
    self.assertEqual(st["schools"]["S010000737"]["dong"], "1168010300")

def test_no_data_is_empty_not_error(self):      # "해당 시도 및 시군구에 데이터가 존재하지 않습니다" → [] 이고 errors 없음
def test_failed_sgg_not_marked_done(self):      # 학교 호출이 Transient면 sgg_done에 안 들어감
def test_career_falls_back_to_file(self):       # 52가 전부 빈 결과 → 파일 경로 사용, grad/sci/flang/auto 채워짐
def test_zero_graduates_kept(self):             # grad=0 학교도 저장 (진학률 계산은 output에서 None)
```
(`SCHOOL_GN`, `GRADE_GN`은 2026-12-08에 받은 강남 서울개원초 응답 모양: `COL_S1..COL_S6`, `COL_SUM`, `ADRCD_CD`, `FOND_SC_CODE`, `COEDU_SC_CODE`, `LTTUD`, `LGTUD`.)

- [ ] **Step 3: 실패 확인** — `python -m unittest tests.test_school -v`
- [ ] **Step 4: 구현** — `si_call`, `fetch_career`, `update`, 캐시 함수들.
- [ ] **Step 5: 통과 확인**
- [ ] **Step 6: 실제로 한 시군구만 받아 보기** — `python -c "import school,json; …update(keys, None)…"`를 대구 수성구(27260) 하나로 제한하는 인자(`only=["27260"]`)로 실행 → 학교 수(초·중·고)와 진로 칸이 채워졌는지 숫자만 출력 (키 출력 금지).
- [ ] **Step 7: 커밋** — `git commit -m "학군: 학교알리미·나이스 받기와 상태 저장"`

---

### Task 3: 학업성취 (achieve.py)

**Files:**
- Create: `achieve.py`
- Test: `tests/test_achieve.py`

**Interfaces:**
- Consumes: Task 2의 상태(`schools`), `school._open`.
- Produces:
  - `achieve.is_kem(subject: str) -> bool` — 국어·영어·수학 계열 과목 이름인지 (`국어, 문학, 화법, 독서, 언어와 매체, 영어, 수학, 확률과 통계, 미적분, 기하` 등으로 시작).
  - `achieve.a_ratio(rows: list[dict]) -> float | None` — 행 `{subject, students, a_pct}` 중 is_kem인 것의 학생 수 가중 A 비율. 학생 수 합 0이면 None.
  - `achieve.percentiles(values: dict[str, float]) -> dict[str, int]` — 0~100 정수, 같은 값은 같은 점수, 가장 높은 값 = 100.
  - `achieve.update(state: dict, deadline_s: float = 18000) -> dict` — 중·고 학교마다 최신 공시 학기 '교과별 학업성취 사항'을 1초 간격으로 받아 `state["achieve"] = {"term": "2026-2", "raw": {code: a_ratio}, "score": {code: 0~100}}`. 이미 같은 학기를 다 받았으면 바로 끝.

- [ ] **Step 1: 화면 주소 찾기** — 브라우저로 학교알리미 학교 한 곳(예: 대구 경신고)의 '교과별 학업성취 사항' 화면을 열고 네트워크 요청에서 자료 주소·응답 모양을 확인. robots.txt(전부 허용) 범위인지 다시 확인. 주소와 응답 칸을 `achieve.py` 상단 주석에 적는다. 화면 주소가 없거나 막히면 멈추고 사용자에게 "에듀데이터서비스 신청"으로 바꿀지 묻는다.
- [ ] **Step 2: 실패하는 테스트 작성**

```python
def test_kem(self):
    self.assertTrue(achieve.is_kem("수학Ⅰ")); self.assertTrue(achieve.is_kem("문학")); self.assertFalse(achieve.is_kem("통합사회"))

def test_a_ratio_weighted(self):
    rows = [{"subject": "국어", "students": 100, "a_pct": 40.0}, {"subject": "수학", "students": 300, "a_pct": 20.0},
            {"subject": "체육", "students": 400, "a_pct": 90.0}]
    self.assertAlmostEqual(achieve.a_ratio(rows), 25.0)
    self.assertIsNone(achieve.a_ratio([{"subject": "국어", "students": 0, "a_pct": 0}]))

def test_percentiles(self):
    self.assertEqual(achieve.percentiles({"a": 10.0, "b": 20.0, "c": 20.0, "d": 30.0}), {"a": 0, "b": 50, "c": 50, "d": 100})

def test_paced_one_per_second(self):   # time.sleep mock: 학교 3곳 → sleep 합계 ≥ 2초
def test_same_term_skips(self):        # term이 같고 모두 받았으면 _open 0번
```
- [ ] **Step 3: 실패 확인** — `python -m unittest tests.test_achieve -v`
- [ ] **Step 4: 구현**
- [ ] **Step 5: 통과 확인**
- [ ] **Step 6: 실제로 학교 3곳만** 받아 a_ratio 숫자 확인.
- [ ] **Step 7: 커밋** — `git commit -m "학군: 학업성취(국영수 A비율 전국 백분위)"`

---

### Task 4: 서울대·의대 입력 파일과 화면용 output

**Files:**
- Create: `data/snu_med.csv` (머리줄 `year,sido,school,school_code,snu,med,source`, 처음엔 머리줄만 + 주석 한 줄 "베리타스알파 기사 캡처로 입력, 의대=의치한수약 합계")
- Modify: `school.py`
- Test: `tests/test_school.py`

**Interfaces:**
- Consumes: Task 1~3의 상태와 함수, `molit.load_codes`, `molit.region_path`.
- Produces:
  - `school.load_snu_med() -> list[dict]`, `school.match_snu_med(rows, schools) -> tuple[dict[str, dict], list[str]]` — `school_code`가 있으면 그것으로, 없으면 (시·도, 정식 학교명) 정확히 일치로. 못 맞춘 학교 이름 목록 반환. 같은 학교 여러 연도면 가장 최근 연도.
  - `school.output(state: dict) -> dict`:

```text
{"schools": [{"code","name","knd":"초|중|고","path":"대구광역시/수성구","dong":"범어동","fond","coedu",
              "g":[1~6학년]|null,"grow":6학년-3학년|null,"students","per_class",
              "grad","sci","flang","auto","tm":sci+flang+auto,"tm_rate":tm/grad*100|null,
              "achieve":0~100|null,"snu":n|null,"med":n|null}],
 "academy": {"대구광역시/수성구": {"범어동": 512, "?": 3}},
 "meta": {"academy_at","grade_year","career_year","achieve_term","snu_year","unmatched":[...]},
 "pending": ["경기도/수원시/장안구", ...],          # 아직 다 안 받은 시군구 경로
 "updated_at", "errors"}
```
  경로는 `molit.region_path(names[sgg5])`를 `/`로 이은 것 (permits와 같음). pending 시군구의 학교·학원은 넣지 않는다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_output_growth_and_rate(self):     # 6학년 150, 3학년 188 → grow -38; grad 0 → tm_rate None
def test_pending_sgg_excluded(self):       # sgg_done에 없는 시군구 학교는 schools에 없고 pending에 경로가 있음
def test_snu_same_name_other_sido(self):   # '중앙고등학교'가 서울·대구에 있고 csv는 대구 → 대구 학교에만 snu
def test_snu_unmatched_listed(self):       # 없는 학교 이름 → meta.unmatched에 들어감
def test_academy_by_path(self):            # academy by_sgg {"27260": {"2726010100": 5}} → {"대구광역시/수성구": {"범어동": 5}}
```
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `git commit -m "학군: 서울대·의대 입력 파일과 화면용 자료"`

---

### Task 5: 받기 자동화 (서버·빌드·워크플로)

**Files:**
- Create: `.github/workflows/school.yml` — 매주 월 03:17 KST(`cron: "17 18 * * 0"`) + 수동 실행. permits.yml을 본떠: `school-data` 브랜치에서 지난 상태 가져오기 → `python -u school.py`(최대 25분) → `python -u achieve.py`(새 학기일 때만, 최대 5시간, timeout-minutes 330) → `school_state.json`을 `school-data`에 강제 push. env `SCHOOLINFO_API_KEY`, `NEIS_API_KEY`는 secrets에서.
- Modify: `school.py`, `achieve.py` — `if __name__ == "__main__":` 진입점 (env 키 → update → save_cache → 진행 상황 한 줄 출력).
- Modify: `server.py` — `/api/school` (permits 블록과 같은 모양, `school.refresh_in_background` + `school.output`).
- Modify: `build.py` — `school.json` 쓰기, 인덱스 스크립트 줄에 `window.STATIC_SCHOOL_URL = "school.json";` 추가.
- Test: `tests/test_school.py`

**Interfaces:**
- Consumes: Task 2·4의 `mirror`, `load_cache`, `output`, `refresh_in_background`.
- Produces: 정적 사이트 `school.json`, 내 PC `/api/school` — 둘 다 Task 4 `output()` 모양.

- [ ] **Step 1: 실패하는 테스트** — `test_main_uses_env_keys`: env 키로 `update`가 불리고 키 문자열이 출력에 없음(stdout 캡처).
- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인**
- [ ] **Step 3: 로컬 확인** — `python server.py --no-browser` 실행 중 `curl -s localhost:8765/api/school | python -c "import json,sys; d=json.load(sys.stdin); print(len(d['schools']), len(d['pending']))"` → 숫자 두 개.
- [ ] **Step 4: `python build.py` 실행** → `site/school.json` 생김, `site/index.html`에 `STATIC_SCHOOL_URL`.
- [ ] **Step 5: 전체 테스트** — `python -m unittest discover -s tests -q` → OK
- [ ] **Step 6: 커밋** — `git commit -m "학군: 매주 자동 받기, 서버·사이트 연결"` (push 안 함)

---

### Task 6: 학군 화면 (school.js)

**Files:**
- Create: `static/school.js`
- Modify: `static/index.html` — 하위 칸 버튼 `<button type="button" role="tab" data-sub="school" aria-selected="false">학군</button>`(미래전망 다음), `<div id="re-school" hidden>` 안에 차트 칸 4개(`chart-sch1`~`chart-sch4`, 2×2), 표 칸 4개(`sch-t-dong`, `sch-t-ele`, `sch-t-mid`, `sch-t-high`) 각각 제목·검색 입력·"N곳" 표시. `<script src="school.js" defer>`.
- Modify: `static/realestate.js` — `RE_SUBS.school = []`, `re.onBy.school = new Set()`, `reRender()`에 공급물량처럼 `re.sub === "school"`이면 `re-school`을 보이고 `schRender(key)` 호출(기간 선택 숨김). `reInit()`에서 `window.STATIC_SCHOOL_URL` 또는 `/api/school`을 불러 `SCH.data`에.
- Modify: `static/style.css` — `.sch-grid`(2×2, 1200px 이하 1열), 표는 기존 `.sup-t`처럼 + `th` 클릭 커서·화살표, 숫자 칸 색 단계.

**Interfaces:**
- Consumes: Task 4 `output()` 모양.
- Produces (school.js 전역): `SCH = { data: null }`, `schPath(kbKey) -> string | null` (supply.js `supPermits`의 이름 맞추기 규칙: `last`, `last+"시"`, `last` 끝 `시` 제거; `개구$` 묶음과 level 0 전국은 null 아님 — 전국은 `""`로 전체), `schRender(kbKey)`, `schTable(elId, cols, rows)` (cols: `{k, label, num?, heat?}`; 제목 클릭 → 내림↔오름, 검색은 학교명·동 이름 부분 일치).

화면 규칙 (스펙 그대로):
- ① 학원 많은 지역: 하위 지역 합계 TOP 7 (전국→시·도, 시·도→시군구, 구 있는 시→구). 고른 곳 바로 아래가 동이면 ① 칸을 숨긴다.
- ② 학원 많은 동 / ③ 특목·자사고 진학 많은 동(`tm` 합) / ④ 서울대·의대 많은 동(`snu+med` 합): 고른 지역 안 동 TOP 7, 막대 라벨 "범어동\n수성구".
- 표: [학교] 동별 초·중·고 수와 합산 / [초] `g`, `grow`, `students`, `per_class` / [중] `grad, sci, flang, auto, tm, tm_rate, achieve` / [고] `grad, med, snu, snu+med, achieve` — 칸 이름은 스펙 표 그대로, 의대 칸은 `의대(의치한수약)`.
- 아래 안내(`re-note`): 학원 기준일, 학생 수·진학 공시연도, 학업성취 학기("내신 기반이라 학교마다 시험 난이도 차이가 있어 보조 지표"), 서울대·의대 입시연도와 "베리타스알파 집계, 상위권 학교 위주·공개 거부 학교 제외", `pending`이 있으면 "받는 중: OO 외 N곳".
- 묶음 지역(`개구$`)을 고르면 "학군 자료는 시·군·구를 골라 주세요."

- [ ] **Step 1: 구현** (index.html → realestate.js 연결 → school.js → style.css)
- [ ] **Step 2: 브라우저 확인** — `http://localhost:8765/#realestate` → 학군 칸: (a) 대구광역시: 차트 4개, 표 4개 (b) 대구 수성구: ① 숨김, 차트 3개 (c) 표 제목 클릭 두 번 → 순서 뒤집힘 (d) 검색 "범어" → 범어동 학교만 (e) 경기도 수원시 → 아래 구 합산 (f) 강남11개구 → 안내 문구 (g) 콘솔 오류 없음, 모바일 폭(375px)에서 표 가로 스크롤.
- [ ] **Step 3: 전체 테스트** — `python -m unittest discover -s tests -q` → OK
- [ ] **Step 4: 커밋** — `git commit -m "학군 화면: TOP7 막대 4개와 정렬·검색 표 4개"`

---

### Task 7: 공표일정 줄 추가와 마무리

**Files:**
- Modify: `static/index.html` — 공표일정 탭 '부동산' 표 끝에 5줄 (칸: 통계 | 발표 기관 | 주기 | 공표일 | 나오는 자료):
  - 학교 · 학년별 학생 수 | 교육부 학교알리미 | 매년 | 5월쯤 (정시공시) | 그해 4월 1일 기준
  - 졸업생 진로 (특목 · 자사고 진학) | 교육부 학교알리미 | 매년 | 5월쯤 | 직전 2월 졸업생
  - 교과별 학업성취 | 교육부 학교알리미 | 연 2회 | 4월 · 9월 | 직전 학기
  - 국영수 학원 | 시·도교육청 (나이스) | 수시 | 등록 · 폐원되는 대로 | 현재 영업 중인 학원
  - 서울대 · 의대(의치한수약) 합격자 | 베리타스알파 (언론 집계) | 매년 | 3~4월 (기사) | 그해 입시 결과, 사이트에는 직접 입력
  (공시 시기는 Task 2·3에서 실제 공시연도·학기를 보고 맞으면 그대로, 다르면 고친다.)

- [ ] **Step 1: 줄 추가 → 브라우저로 `#schedule` 확인**
- [ ] **Step 2: 전체 테스트** → OK
- [ ] **Step 3: 커밋** — `git commit -m "공표일정: 학군 자료 일정 추가"`
- [ ] **Step 4: 사용자에게 보고** — 로컬에서 볼 수 있는 것, 아직 비어 있는 것(서울대·의대는 기사 캡처 필요, 전국 학교는 첫 실행 뒤), 그리고 깃허브에 올리려면 (1) Secrets 두 개 등록 (2) push가 필요하다고 알리고 허락을 묻는다. 허락 없이 push·Secrets 등록 금지.
