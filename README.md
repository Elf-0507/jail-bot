# 제일봇 · 제일콩

마산제일고 마스코트 제일콩의 말투로 대답하는 Flask/Gemini 챗봇입니다.

## 공식 홈페이지 자료 연결

- `school_data/knowledge.json.gz`: 학교 공식 홈페이지 공개 본문 스냅샷
- `school_data/coverage.json`: 수집 시각, 메뉴·게시판별 범위, 누락·오류 기록
- `sync_school_calendar.py`: 공개 학사일정·급식 달력 보충
- `school_knowledge.py`: 한국어 부분어 검색으로 질문과 관련 있는 문단을 선택
- `app.py`: 선택한 자료를 Gemini에 전달하고 인용한 원문의 링크를 반환
- `index.html`: 답변 아래 출처 및 자료 수집일 표시

이는 모델 재훈련이나 홈페이지 전체를 모델에 영구 암기시키는 작업이 아닙니다.
저장된 공식 자료를 질문마다 찾아 전달하고, 관련 공개 페이지와 게시판의 최근 글을 조회해 보충합니다.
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

- 기존 Render Environment의 `GOOGLE_API_KEY`를 사용합니다. `GEMINI_API_KEY`도 지원합니다.
- 기본 모델: `gemini-3.1-flash-lite`. 일시적인 모델 장애 때만 `gemini-3.5-flash-lite`로 한 번 전환합니다.
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn app:app`
- OpenAI API는 호출하지 않습니다. 기존 OpenAI 키가 서버에 남아 있어도 대화 요청에 사용하지 않습니다.

### Gemini Flash-Lite 일반 대화

`gemini_chat.py`가 Google의 공식 generateContent REST API를 호출합니다.
일반·학교 대화와 이미지 프롬프트 변환 모두 같은 Gemini 경로를 사용하고, 제일콩 말투와 출처 표시는 유지합니다.
`GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL`은 Flash-Lite 이름만 허용합니다. 대체 모델 값을 비우면 동일 모델에 한 번 재시도합니다.
일시적인 500/502/503/504, 404, 타임아웃에만 짧은 backoff 뒤 최대 한 번 재시도합니다.
키 오류·무료 사용량 한도·안전 필터에는 재시도하지 않습니다. 전체 대기 예산은 22초이며, 출력이 길이 제한으로 끊기면 표시합니다.
성공한 대체 모델은 60초간 우선 사용합니다. 두 모델이 모두 실패한 요청은 정상 답변으로 가장하지 않습니다.
키나 공급자의 오류 원문은 브라우저로 보내지 않습니다. NEIS 조회는 모델 장애와 독립적으로 유지됩니다.

Flash-Lite는 무료 등급을 제공하지만, 무료 사용 한도와 대상 여부는 Google 프로젝트의 계정·요금 설정에 따릅니다.
이 코드는 결제 계정이나 요금 등급을 활성화하지 않으며, 무료 한도를 초과해 다른 유료 제공자로 자동 전환하지 않습니다.
https://aistudio.google.com/docs/models/gemini-3.1-flash-lite#pricing

### NEIS 실시간 급식·시간표

Render의 Environment에서 `NEIS_API_KEY`에 NEIS 인증키를 추가하고 재배포합니다.
기존 이름 `NEIS_KEY`도 지원합니다. 키 값은 코드·브라우저·Gemini에 전달하지 않습니다.
학교 코드는 경남교육청 `S10`, 마산제일고 `9010092`입니다.

- `오늘 급식`, `내일 점심`, `11월 23일 급식`, `이번 주 급식`
- `내일 1학년 1반 시간표`, `다음 주 2학년 3반 시간표`
- 학년·반이 없으면 먼저 묻고, 다음 메시지의 `1학년 1반`으로 이어서 조회합니다.

급식·시간표 요청은 저장된 홈페이지 자료와 Gemini 답변을 우회하여 공식 NEIS API를 직접 호출합니다.
조회 결과는 최대 5분간 캐시하고 실제 조회 시각을 표시합니다.
키 미설정·네트워크/API 오류·등록 정보 없음은 구분하며, 예전 식단이나 추측한 수업으로 대체하지 않습니다.
개별 변경 수업은 학교 공지를 함께 확인해야 합니다.

### 학교 행사와 공개 게시판 조회

- 날짜나 월을 지정한 행사 질문은 학교 월간행사일정을 우선 조회합니다. 연결이 어려울 때는 기존 키로 나이스 학사일정을 조회하고, 둘 다 연결이 어려우면 저장된 달력과 확인 시각을 표시합니다.
- 최근 공지·가정통신문·시험 시간표·서식·홈페이지 팝업은 공식 게시글 링크와 함께 바로 안내합니다. 시험 시간표는 반별 수업 시간표와 구분합니다.
- 등록된 공개 메뉴에서 질문과 관련된 글을 조회해 기존 자료와 함께 검색합니다. 월간 달력과 공개 페이지는 30분간 재사용합니다. 첨부에만 있는 내용은 게시글에서 확인하도록 안내합니다.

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

## 계절·시간·날씨 풍경

- `KMA_API_KEY`: 공공데이터포털 기상청 단기예보 조회서비스 인증키. Render 환경변수에만 저장하며 브라우저로 전송하지 않습니다.
- `/api/campus-scene`: 마산제일고 고정 위치(35.2615368, 128.5052569)를 기상청 5km 격자로 변환해 초단기실황·초단기예보를 조회합니다. 방문자 위치는 사용하지 않습니다.
- Asia/Seoul 날짜의 사계절, 학교 위치의 근사 일출·일몰로 아침/낮/저녁/밤을 선택합니다. 옷은 계절별 기본/우산 16종, 배경은 맑음/흐림/젖은 풍경 48종입니다.
- 날씨는 프로세스별 15분 캐시, 실패 시 최근 2시간 이내 자료만 표시하며 오래된 자료임을 알립니다. 그 이후에는 계절·시간만 반영하고 강수 효과를 끕니다. 실패 후 60초 재시도 제한을 둡니다.
- 비 효과는 Canvas에서 캐릭터 알파 윤곽·채팅창과 충돌하고 우산 아래로 통과하지 않습니다. 우산 표면 물튀김은 그리지 않으며 가장자리 낙수와 채팅창 테두리 흐름만 표현합니다. 배경에 빗줄기를 구워 넣지 않습니다.
- 날씨 요약을 펼치면 기상청 출처·자료 시각과 움직임 제어가 나옵니다. 시스템 동작 줄이기 및 숨겨진 탭에서는 효과를 멈춥니다.
- 로컬 호스트에서만 `?scene-preview=winter,day,rain`으로 외부 API 없이 장면을 점검할 수 있습니다. 공개 서버에서는 이 매개변수를 무시합니다.
- 위치 근거: https://ko.wikipedia.org/wiki/마산제일고등학교 · 날씨: https://www.data.go.kr/data/15084084/openapi.do

## 전체 확인

```sh
python -m unittest discover
```

검색·출처·입력 검증·HTML 추출 및 자료 파일 누락 처리를 확인합니다.
Gemini의 실제 응답은 별도로 실제 API 키가 있는 배포 환경에서 확인해야 합니다.

## 전용 로딩 화면과 정적 프런트엔드

`node scripts/build-frontend.mjs`로 공개 파일만 `dist/`에 복사합니다. Render Static Site의 Build Command는 이 명령, Publish Directory는 `dist`입니다. 정적 빌드는 기존 `https://jail-bot-r4zi.onrender.com`을 API 주소로 사용하며 키는 포함하지 않습니다.

접속하면 로딩 화면만 표시하고 `/api/ready`를 최대 90초 동안 확인합니다. 연결 후 날씨 조회와 선택된 배경·캐릭터의 이미지 디코딩이 완료되어야 대화 화면을 공개합니다. 날씨 실패 시 계절·시간 기본 장면을 사용하고, 해당 이미지 실패 시 기존 기본 자산을 사용합니다. 계속 실패하면 화면을 숨긴 채 다시 시도 버튼을 표시합니다. 준비 확인은 Gemini 호출을 발생시키지 않습니다.

기존 도메인을 정적 사이트로 옮겨야 Render 절전 대기 화면도 대체됩니다. 백엔드의 `onrender.com` 주소는 계속 유지해야 합니다.
