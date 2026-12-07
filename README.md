# 제일봇 · 제일콩

마산제일고 마스코트 제일콩의 말투로 대답하는 Flask/OpenAI 챗봇입니다.

## 공식 홈페이지 자료 연결

- `school_data/knowledge.json.gz`: 학교 공식 홈페이지 공개 본문 스냅샷
- `school_data/coverage.json`: 수집 시각, 메뉴·게시판별 범위, 누락·오류 기록
- `sync_school_calendar.py`: 공개 학사일정·급식 달력 보충
- `school_knowledge.py`: 한국어 부분어 검색으로 질문과 관련 있는 문단을 선택
- `app.py`: 선택한 자료를 OpenAI에 전달하고 인용한 원문의 링크를 반환
- `index.html`: 답변 아래 출처 및 자료 수집일 표시

이는 모델 재훈련이나 홈페이지 전체를 모델에 영구 암기시키는 작업이 아닙니다.
저장된 공식 자료를 질문마다 찾아 전달하는 방식입니다. 실시간 홈페이지 조회와 자동 갱신은 하지 않습니다.
기존 코드에 들어 있던 출처 미확인 학교생활 설명은 공식 자료 검색으로 대체했습니다.
제일콩의 말투와 학교 자료 검색과 출처 표시 방식은 유지합니다.

### 수집 범위와 한계

홈페이지 메뉴에 연결된 학교소개·기숙사·교육과정·규칙·소식 등 공개 HTML과 게시판 이전 페이지를 수집합니다.
학교소개 고정 페이지의 이미지 일부는 macOS Vision의 한국어 OCR로 보충합니다.
학교 홈페이지 robots.txt에서 금지한 첨부파일 다운로드, 로그인/권한 제한 자료, 외부 사이트는 수집하지 않습니다.
게시판 사진 전체, 동영상, 달력의 과거·미래 모든 월은 포함하지 않습니다. 현재 스냅샷의 달력 범위는 2026년 1월~2027년 2월입니다.
OCR의 날짜·숫자·고유명사는 오인식할 수 있으므로 중요한 내용은 원문 재확인이 필요합니다.
수집 실패·빈 게시판도 coverage.json에 기록합니다. 모든 정보를 빠짐없이 수집했다는 의미는 아닙니다.

지난 연도의 공지와 현재 규정을 구분하도록 작성일·수집일을 모델에 제공합니다.
수집된 자료에 근거가 없는 학교 정보는 모른다고 답하도록 지침을 설정합니다.
사용자가 묻지 않은 개인정보를 따로 수집하거나 로그인하지 않습니다.

## Render

- Render Environment에 `OPENAI_API_KEY`를 비밀값으로 추가합니다. 키를 소스나 브라우저에 넣지 않습니다.
- 기본 모델은 `gpt-6-luna`이며, `OPENAI_MODEL`로 Responses API 호환 모델을 지정할 수 있습니다.
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn app:app`
- 새 코드를 배포하면 포함된 스냅샷을 읽습니다. 서버 시작/질문 처리 중 전체 홈페이지를 수집하지 않습니다.
- OpenAI API 이용 잔액과 프로젝트 권한이 필요합니다. ChatGPT 구독과 API 이용 설정은 별도로 확인합니다.

### 일반 대화 연결

`openai_chat.py`가 공식 OpenAI Responses API를 호출합니다. 제일콩 페르소나와 학교 자료를 매 요청에 전달합니다.
기존처럼 단일 요청으로 동작하며 서버에 응답을 저장하도록 요청하지 않습니다(`store: false`). 이는 Zero Data Retention 보장이 아닙니다.
기본 GPT-6 모델에서는 빠른 대화를 위한 reasoning none, verbosity medium과 재사용 페르소나의 명시적 캐시 경계를 사용합니다.
기존 최대 출력 4096 토큰을 유지하고, 길이 제한으로 끊긴 답변에는 안내를 붙입니다.
연결 3초·응답 20초 제한을 사용하며 자동 유료 모델 전환이나 재시도는 하지 않습니다.
인증 실패, 이용 잔액 부족, 요청 빈도 제한, 모델 접근 실패와 타임아웃은 구분합니다. 공급자 오류 원문이나 키 값은 브라우저에 전달하지 않습니다.
NEIS 조회는 OpenAI 연결과 독립적으로 유지됩니다.

운영 설정 순서: OpenAI에서 만든 키를 Render 서비스의 Environment에 `OPENAI_API_KEY`로 저장하고 재배포합니다.
키를 담은 로컬 env 파일은 Flask의 정적 파일 폴더 밖에 보관하고 GitHub에 커밋하지 않습니다.

### NEIS 실시간 급식·시간표

Render의 Environment에서 `NEIS_API_KEY`에 NEIS 인증키를 추가하고 재배포합니다.
기존 이름 `NEIS_KEY`도 지원합니다. 키 값은 코드·브라우저·OpenAI에 전달하지 않습니다.
학교 코드는 경남교육청 `S10`, 마산제일고 `9010092`입니다.

- `오늘 급식`, `내일 점심`, `11월 23일 급식`, `이번 주 급식`
- `내일 1학년 1반 시간표`, `다음 주 2학년 3반 시간표`
- 학년·반이 없으면 먼저 묻고, 다음 메시지의 `1학년 1반`으로 이어서 조회합니다.

급식·시간표 요청은 저장된 홈페이지 자료와 OpenAI 답변을 우회하여 공식 NEIS API를 직접 호출합니다.
조회 결과는 최대 5분간 캐시하고 실제 조회 시각을 표시합니다.
키 미설정·네트워크/API 오류·등록 정보 없음은 구분하며, 예전 식단이나 추측한 수업으로 대체하지 않습니다.
개별 변경 수업은 학교 공지를 함께 확인해야 합니다.

## 자료 갱신

Python 환경에서:

```sh
pip install -r requirements.txt
python sync_school.py
python sync_school_calendar.py --year 2026 --output /tmp/calendar.json
python -c 'from sync_school_calendar import merge; merge("school_data/knowledge.json.gz", "/tmp/calendar.json")'
```

기본 제한은 10,000페이지이며 도달 여부를 coverage.json에 기록합니다.
실패한 수집을 재개할 때는 `--cache-dir PATH`로 기존 HTML 캐시를 지정할 수 있습니다.
일반 실행은 매번 새 캐시를 만들어 최신 자료를 가져옵니다.
갱신 결과를 검토한 뒤 스냅샷과 coverage.json을 커밋하고 재배포합니다.

고정 소개 페이지 이미지의 OCR 보충은 macOS에서 선택적으로 실행합니다:

```sh
swiftc ocr_school.swift -o /tmp/jeil-school-ocr
python enrich_school_images.py --main-file MAIN_HTML --html-cache HTML_CACHE --image-cache IMAGE_CACHE --output OCR_JSON --executable /tmp/jeil-school-ocr
python -c 'from enrich_school_images import merge_ocr_data; merge_ocr_data("school_data/knowledge.json.gz", "OCR_JSON")'
```

이미지 인식은 Render 실행에 필요하지 않으며 API 비용을 발생시키지 않습니다.
학교 홈페이지: https://masanjeil-h.gne.go.kr/masanjeil-h/main.do

## 확인

```sh
python -m unittest discover -p test_school_knowledge.py
```

검색·출처·입력 검증·HTML 추출 및 자료 파일 누락 처리를 확인합니다.
OpenAI의 실제 응답은 별도로 실제 API 키가 있는 배포 환경에서 확인해야 합니다.
