"""Read the public school calendar and recently published school pages."""
import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

from neis_live import NeisError, dates_for
from school_knowledge import terms
from sync_school import AGENT, HOME, ROOT, canonical, clean, parse_page

KST = ZoneInfo('Asia/Seoul')
CALENDAR = ROOT + '/masanjeil-h/sv/schdulView/schdulCalendarView.do?mi=506645'
CALENDAR_FEED = ROOT + '/masanjeil-h/sv/schdulView/selectSvList.do'
NEIS_CALENDAR = 'https://open.neis.go.kr/portal/data/service/selectServicePage.do?infId=OPEN17220190722175038389180&infSeq=2'
FRESH_FOR = 1800
KEEP_FOR = 86400

TOPICS = (
    (r'연간\s*(?:학사\s*)?일정', ('연간학사일정', '월간행사일정')),
    (r'시험|고사|수행평가|평가계획', ('평가계획',)),
    (r'출결|결석|조퇴|체험학습|전편입|전입|서식|신청서|양식', ('각종 양식', '학교규칙')),
    (r'기숙사|청강학사|귀가|귀사|외박', ('청강학사현황 및 안내', '학사게시판')),
    (r'입학|모집요강|농어촌|신입생|배정|반편성', ('모집요강', '농어촌 입학전형 안내', '공지사항')),
    (r'팝업|홈페이지\s*(?:첫\s*화면|알림)|홈\s*팝업', ('홈페이지 알림', '공지사항')),
    (r'학부모.*동아리', ('운영계획', '학부모동아리 활동')),
    (r'방과\s*후|특강', ('강좌소개', '운영계획 및 성과')),
    (r'공동교육과정|공동\s*교육|수강신청', ('학교연합공동교육과정', '공지사항')),
    (r'선택과목|편제|교육과정|학점제', ('전학년 교육과정', '고교학점제 운영')),
    (r'동아리|봉사|자율활동|시상|창체', ('자율동아리', '동아리', '연간계획표', '연간시상계획', '봉사활동')),
    (r'진학|설명회|입시|수능|진로', ('진로진학정보', '진로활동', '최근 3년 진학현황')),
    (r'축전|축제|작품전|학생회|사진|갤러리|교육성과', ('제일축전/작품전', '학생회활동', '월별교육성과', '포토뉴스')),
    (r'안전|상담|폭력|보건|건강', ('보건교육', '학교폭력예방', '운영안내', '학생자료')),
    (r'급식실|급식소|영양|알레르기|급식비', ('급식소알리미', '영양상담', '학교급식')),
    (r'교칙|학칙|생활규정|휴대전화|휴대폰|야자', ('학교규칙',)),
    (r'학교 상징|교훈|교가|교표|교목|교화', ('학교상징',)),
    (r'연혁|개교|설립|학교현황|학생\s*수|학급\s*수', ('연혁', '현황', '연도별 졸업일자')),
    (r'주소|찾아오|교통|전화|연락처|배치도|교직원|시설', ('찾아오시는 길', '학교배치도', '교직원소개', '학교둘러보기')),
    (r'특색교육|4무|CHAMP|역점과제', ('4無운동', 'CHAMP교육', '기타 특색 교육', '역점과제')),
    (r'AI\s*중점|교과특성|수학나눔|연구학교|시범학교', ('AI 중점 학교', '교과특성화학교', '수학나눔학교')),
    (r'교사\s*연수|교원역량|학습공동체|연수원', ('교원역량개발지원', '전문적학습공동체', '연수원학교', '교사자료실')),
    (r'법인|정관|이사회', ('정관', '이사회(임원현황, 회의록)', '예산 / 결산')),
    (r'운영위원|운영위', ('운영위게시판', '규정', '명단', '사이버학교운영위원회')),
    (r'학교예산|학교회계|결산|발전기금|경비|상품권|업무추진비|출장공개', ('학교회계', '학교발전기금', '수익자부담경비', '학교예산 학부모참여방')),
    (r'민원|증명서|정보공개|개인정보', ('전자민원서비스안내', '정보공개제도안내', '개인정보처리방침', '정보공개청구')),
    (r'채용|채용공고', ('채용정보',)),
    (r'가정\s*통신문', ('가정통신문',)),
    (r'공지|학교\s*소식', ('공지사항', '가정통신문')),
)
TARGET_EVENTS = (
    ('방학', r'방학'), ('개학', r'개학'), ('졸업식', r'졸업'), ('입학식', r'입학'),
    ('종업식', r'종업'), ('제일축전', r'제일축전|학교축제|축제'),
    ('시험', r'시험|고사|지필평가'),
)


class SchoolUnavailable(Exception):
    pass


def as_date(value):
    value = str(value or '').strip()
    for pattern, fmt in ((r'^\d{8}(?!\d)', '%Y%m%d'), (r'^\d{4}[-/.]\d{2}[-/.]\d{2}', '%Y-%m-%d')):
        match = re.match(pattern, value)
        if match:
            return datetime.strptime(re.sub(r'[/.]', '-', match.group()), fmt).date()
    raise ValueError('missing school date')


def schedule_range(question, today):
    explicit_day = re.search(r'\d{1,2}월\s*\d{1,2}일|\b20\d{2}[-./]\d{1,2}[-./]\d{1,2}|\b\d{1,2}/\d{1,2}\b', question)
    relative_day = re.search(r'오늘|내일|모레|어제|[월화수목금토일]요일', question)
    week = re.search(r'(이번|다음|지난)\s*주(?:간)?|주간|일주일', question)
    if week:
        base = dates_for(question, today)[0] if explicit_day else today
        first = base - timedelta(days=base.weekday())
        period = week.group(1)
        if period == '다음' and not explicit_day:
            first += timedelta(days=7)
        elif period == '지난' and not explicit_day:
            first -= timedelta(days=7)
        weekday = re.search(r'([월화수목금토일])요일', question)
        if weekday:
            day = first + timedelta(days='월화수목금토일'.index(weekday.group(1)))
            return day, day
        return first, first + timedelta(days=6)
    if explicit_day or relative_day:
        return dates_for(question, today)
    match = re.search(r'(?:(20\d{2})년\s*)?(\d{1,2})월', question)
    if match:
        month = date(int(match.group(1) or today.year), int(match.group(2)), 1)
    else:
        month = today.replace(day=1)
        if re.search(r'다음\s*달', question):
            month = (month + timedelta(days=32)).replace(day=1)
        elif re.search(r'지난\s*달', question):
            month = (month - timedelta(days=1)).replace(day=1)
    return month, month.replace(day=calendar.monthrange(month.year, month.month)[1])


def board_posts(html, url, label):
    region = BeautifulSoup(html, 'html.parser').select_one('.sub_content_wb')
    if region is None:
        raise SchoolUnavailable()
    posts = {}
    for link in region.select('a[href*="selectNttInfo.do"]'):
        target = canonical(link['href'], url)
        title = clean(link.get_text(' ', strip=True))
        row = link.find_parent('tr')
        match = re.search(r'20\d{2}[.\-/]\d{2}[.\-/]\d{2}', row.get_text(' ', strip=True)) if row else None
        if not target or not title or not match:
            continue
        posts[target] = {
            'title': title, 'url': target, 'category': label,
            'published_date': as_date(match.group()).isoformat(),
            'has_unread_media': bool(row.select_one('[alt*="첨부"], [title*="첨부"], .file')),
        }
    if not posts and not re.search(r'등록된\s*(?:게시물|게시글|자료)|전체\s*0\s*건', region.get_text(' ', strip=True)):
        raise SchoolUnavailable()
    return sorted(posts.values(), key=lambda post: post['published_date'], reverse=True)


class SchoolLive:
    def __init__(self, coverage=None):
        path = coverage or Path(__file__).parent / 'school_data' / 'coverage.json'
        try:
            menus = json.loads(Path(path).read_text(encoding='utf-8'))['coverage']['menus']
        except (OSError, ValueError, KeyError, TypeError):
            menus = {}
        self.sections = {label: url for url, label in menus.items() if label and canonical(url)}
        self.sections['홈페이지 알림'] = HOME
        self.cache = {}
        self.retry_at = {}
        self.loading = set()
        self.lock = Lock()

    def _cached(self, key, fetch, ttl=FRESH_FOR):
        now = monotonic()
        with self.lock:
            saved = self.cache.get(key)
            if saved and now - saved[0] < ttl:
                return saved[1], saved[2], False
            if key in self.loading or now < self.retry_at.get(key, 0):
                if saved and now - saved[0] < ttl + KEEP_FOR:
                    return saved[1], saved[2], True
                raise SchoolUnavailable()
            self.loading.add(key)
        try:
            value = fetch()
            checked = datetime.now(KST).isoformat()
            with self.lock:
                if len(self.cache) >= 240:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = monotonic(), value, checked
                self.retry_at.pop(key, None)
            return value, checked, False
        except (SchoolUnavailable, requests.RequestException, ValueError, TypeError, KeyError):
            with self.lock:
                if len(self.retry_at) >= 240:
                    self.retry_at.pop(next(iter(self.retry_at)))
                self.retry_at[key] = monotonic() + 60
            if saved and now - saved[0] < ttl + KEEP_FOR:
                return saved[1], saved[2], True
            raise SchoolUnavailable() from None
        finally:
            with self.lock:
                self.loading.discard(key)

    def _check_public(self, url):
        def rules():
            response = requests.get(ROOT + '/robots.txt', headers={'User-Agent': AGENT},
                                    timeout=(1.5, 2.5), allow_redirects=False)
            if response.status_code != 200:
                raise SchoolUnavailable()
            parser = RobotFileParser()
            parser.parse(response.text.splitlines())
            return parser

        robots, _, _ = self._cached('robots', rules, ttl=KEEP_FOR)
        if not robots.can_fetch(AGENT, url):
            raise SchoolUnavailable()

    def _public_page(self, client, url):
        deadline = monotonic() + 4
        for _ in range(5):
            if not canonical(url) and url != ROOT + '/sso/agentInitProc.jsp':
                raise SchoolUnavailable()
            self._check_public(url)
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            response = client.get(url, timeout=(min(1.5, remaining), min(2.5, remaining)), allow_redirects=False)
            if response.status_code == 200 and 'html' in response.headers.get('Content-Type', ''):
                response.encoding = 'utf-8'
                return response.text
            if not response.is_redirect:
                break
            url = urljoin(url, response.headers['Location'])
        raise SchoolUnavailable()

    def _html(self, url):
        with requests.Session() as client:
            client.headers['User-Agent'] = AGENT
            return self._public_page(client, url)

    def _calendar_month(self, month):
        start = month.replace(day=1)
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        dates = {'monthFirst': start.strftime('%Y/%m/%d'), 'monthEnmt': end.strftime('%Y/%m/%d')}

        def fetch():
            self._check_public(CALENDAR)
            self._check_public(CALENDAR_FEED)
            with requests.Session() as client:
                client.headers['User-Agent'] = AGENT
                self._public_page(client, CALENDAR)
                response = client.post(
                    CALENDAR_FEED, data={'sysId': 'masanjeil-h', **dates},
                    headers={'Origin': ROOT, 'Referer': CALENDAR, 'X-Requested-With': 'XMLHttpRequest'},
                    timeout=(1.5, 2.5), allow_redirects=False,
                )
                if response.status_code != 200:
                    raise SchoolUnavailable()
            payload = response.json()
            if not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload):
                raise SchoolUnavailable()
            rows = []
            for row in payload:
                if 'bgnde' not in row:
                    continue
                begin = as_date(row['bgnde'])
                finish = as_date(row['endde']) if row.get('endde') else begin
                title = BeautifulSoup(row.get('schdulTitle') or '', 'html.parser').get_text(' ', strip=True)
                if title and begin <= finish:
                    rows.append((begin, finish, title))
            return rows

        rows, checked, stale = self._cached(('calendar', start), fetch)
        return rows, checked, stale, CALENDAR + '&' + urlencode(dates)

    def calendar_reply(self, question, knowledge, neis, today=None):
        if not re.search(r'일정|행사|방학|개학|졸업식|입학식|종업식|제일축전|(?:시험|고사)\s*(?:기간|언제)', question):
            return None
        if re.search(r'연간|학년도\s*전체|선생님|신청|기숙사|청강학사|방과\s*후|동아리|학생회|교육과정|사진|포스터|시간표|평가계획', question):
            return None
        try:
            start, end = schedule_range(question, today or datetime.now(KST).date())
        except ValueError:
            return {'reply': '앗, 날짜가 쪼끔 헷갈려요오. 몇 월 며칠인지 다시 콕 알려주세요 🎀', 'sources': []}
        months = sorted({(start + timedelta(days=i)).replace(day=1) for i in range((end-start).days + 1)})
        stale = False
        try:
            # Cache each month separately so adjacent week queries share the same result.
            results = [self._calendar_month(month) for month in months]
            rows = [row for result in results for row in result[0]]
            checked = min(result[1] for result in results)
            stale = any(result[2] for result in results)
            sources = [{'number': i, 'title': f'{month:%Y년 %m월} 학교 월간행사일정', 'url': result[3]}
                       for i, (month, result) in enumerate(zip(months, results), 1)]
            heading = '학교 홈페이지 월간행사일정'
        except SchoolUnavailable:
            try:
                items, checked = neis.fetch('SchoolSchedule', start, end)
                rows = []
                for row in items:
                    if row.get('EVENT_NM'):
                        day = as_date(row['AA_YMD'])
                        rows.append((day, day, row['EVENT_NM']))
                sources = [{'number': 1, 'title': '나이스 학사일정', 'url': NEIS_CALENDAR}]
                heading = '나이스 학사일정'
            except (NeisError, KeyError, TypeError, ValueError):
                rows, sources = [], []
                month_keys = {m.strftime('%Y-%m') for m in months}
                for doc in knowledge.documents:
                    if doc.get('category') != '학사일정' or doc.get('calendar_month') not in month_keys:
                        continue
                    sources.append({'number': len(sources)+1, 'title': doc['title'], 'url': doc['url']})
                    for match in re.finditer(r'^(\d{4}/\d{2}/\d{2})(?: ~ (\d{4}[-/]\d{2}[-/]\d{2}))?: (.+)', doc['text'], re.M):
                        first, last, title = match.groups()
                        rows.append((as_date(first), as_date(last or first), title))
                if not sources:
                    return {'reply': '앗, 지금 그 기간의 학사일정에 연결하지 못했어요오. 학교 공식 달력을 확인해 주세요 🎀 [1]',
                            'sources': [{'number': 1, 'title': '학교 월간행사일정', 'url': CALENDAR}]}
                checked = knowledge.collected_at
                stale = True
                heading = '저장된 학교 월간행사일정'
        filtered = [row for row in sorted(set(rows)) if row[0] <= end and start <= row[1]]
        target = next((pattern for word, pattern in TARGET_EVENTS if word in question), None)
        if target:
            filtered = [row for row in filtered if re.search(target, row[2])]
        grade = re.search(r'([123])\s*학년', question)
        if grade:
            def applies_to_grade(row):
                explicit = re.findall(r'((?:[123]\s*[,·ㆍ/、]\s*)*[123])\s*학년', row[2])
                return not explicit or grade.group(1) in ''.join(explicit)
            filtered = [row for row in filtered if applies_to_grade(row)]
        label = str(start) if start == end else f'{start} ~ {end}'
        lines = [f'• {begin:%m/%d}' + (f'~{finish:%m/%d}' if finish != begin else '') + f'  {title}'
                 for begin, finish, title in filtered]
        intro = f'짜잔~! {label} {heading}이에요오 🎀'
        if stale:
            intro += '\n최신 조회가 어려워 마지막으로 확인한 자료를 보여드려요.'
        empty = '이 조회 자료에서는 조건에 맞는 일정이 확인되지 않았어요.'
        markers = ' '.join(f'[{source["number"]}]' for source in sources)
        return {'reply': intro + '\n\n' + ('\n'.join(lines) or empty) + '\n\n' + markers,
                'sources': sources, 'school_checked_at': checked}

    def sections_for(self, question):
        packed = re.sub(r'\s+', '', question).lower()
        explicit = sorted((label for label in self.sections if len(label) >= 4 and
                           re.sub(r'\s+', '', label).lower() in packed), key=len, reverse=True)
        suggested = [label for pattern, labels in TOPICS if re.search(pattern, question, re.I) for label in labels]
        return [(label, self.sections[label]) for label in dict.fromkeys(explicit + suggested)
                if label in self.sections][:3]

    def _section(self, label, url):
        def fetch():
            html = self._html(url)
            if urlsplit(url).path.endswith('/selectNttList.do'):
                return board_posts(html, url, label)
            if url == HOME:
                soup = BeautifulSoup(html, 'html.parser')
                alerts = [clean(node.get('title') or node.get_text(' ', strip=True)) for node in soup.select('.viewPopupBtn')]
                alerts = list(dict.fromkeys(title for title in alerts if title))
                if not alerts:
                    raise SchoolUnavailable()
                return [{'title': label, 'category': label, 'url': HOME,
                         'published_date': '', 'text': '\n'.join(alerts)}]
            doc, _ = parse_page(html, url, label)
            if not doc:
                raise SchoolUnavailable()
            return [doc]

        return self._cached(('section', url), fetch)

    def recent(self, question):
        sections = self.sections_for(question)
        if not sections:
            return [], []

        def load(section):
            label, url = section
            try:
                return self._section(label, url)
            except SchoolUnavailable:
                return None

        # The first request also loads the site's rules; subsequent requests reuse them.
        try:
            self._check_public(HOME)
        except SchoolUnavailable:
            return [], sections
        with ThreadPoolExecutor(max_workers=len(sections)) as pool:
            results = list(pool.map(load, sections))
        docs = []
        for result in results:
            if result:
                items, checked, stale = result
                docs.extend(dict(item, checked_at=checked, stale=stale) for item in items)
        query = set(terms(re.sub(r'최신|최근|알려줘|찾아줘|보여줘|있어|게시글|링크|제콩이|제일콩', '', question)))
        primary_url = sections[0][1]
        docs.sort(key=lambda doc: (
            doc['url'] == primary_url and bool(doc.get('text')) and not doc['stale'],
            bool(re.search(r'변경|정정|수정', doc['title'])) and bool(re.search(r'변경|정정|수정', question)),
            len(query.intersection(terms(doc['title'] + ' ' + doc['category']))),
            doc['published_date'],
        ), reverse=True)
        unique = {}
        for doc in docs:
            unique.setdefault(doc['url'], doc)
        return list(unique.values()), sections

    def detail(self, doc):
        if 'text' in doc:
            return doc

        def fetch():
            parsed, _ = parse_page(self._html(doc['url']), doc['url'], doc['category'])
            if parsed is None:
                raise SchoolUnavailable()
            return parsed

        try:
            parsed, checked, stale = self._cached(('post', doc['url']), fetch)
            return dict(doc, **{k: parsed[k] for k in ('text', 'attachments', 'image_count')},
                        checked_at=checked, stale=stale)
        except SchoolUnavailable:
            return doc

    def details(self, docs):
        if not docs:
            return []
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(self.detail, docs[:2]))

    def links_reply(self, question, docs, sections):
        newest = re.search(r'최신|최근|새\s*(?:글|공지)', question)
        link_request = re.search(r'링크|원문|어디서\s*(?:봐|받|찾)|서식|양식|신청서|(?:시험|고사)\s*시간표|팝업', question)
        simple_board = re.fullmatch(r'\s*(?:학교\s*)?(?:공지(?:사항)?|가정\s*통신문)(?:\s*(?:뭐가?\s*있어|있어|알려\s*줘|보여\s*줘))?[.!?~\s]*', question)
        asks_for_details = re.search(r'언제|몇\s*시|몇\s*명|어떻게|기간|기준|대상|방법', question)
        if not sections or not (link_request or simple_board or newest and not asks_for_details):
            return None
        primary, primary_url = sections[0]
        if primary == '홈페이지 알림':
            popup = next((doc for doc in docs if doc['url'] == primary_url), None)
            if popup:
                text = '\n'.join('• ' + line for line in popup['text'].splitlines())
                return {'reply': f'학교 홈페이지에 표시된 팝업 안내예요오 🎀\n\n{text}\n\n[1]',
                        'sources': [{'number': 1, 'title': primary, 'url': primary_url}],
                        'school_checked_at': popup['checked_at']}
        candidates = [doc for doc in docs if doc['category'] == primary] or docs
        if newest and re.search(r'공지|게시글', question) and not any(doc['published_date'] for doc in candidates):
            candidates = docs
        posts = [doc for doc in candidates if doc['published_date']]
        if newest or simple_board:
            posts.sort(key=lambda doc: doc['published_date'], reverse=True)
        if re.search(r'(?:시험|고사)\s*시간표', question):
            posts = [doc for doc in posts if re.search(r'시험\s*시간표|고사\s*시간표', doc['title'])]
            semester = re.search(r'([12])\s*학기', question)
            if semester:
                posts = [doc for doc in posts if re.search(semester.group(1) + r'\s*학기', doc['title'])]
        if re.search(r'서식|양식|신청서', question):
            if primary == '각종 양식':
                form_types = (
                    (r'출결|결석|조퇴', r'출결|결석|조퇴'),
                    (r'전편입|전입', r'전편입|전입'),
                    (r'체험|여행', r'체험|여행'),
                )
                form = next((title for query, title in form_types if re.search(query, question)), None)
                if form:
                    posts = [doc for doc in posts if re.search(form, doc['title'])]
        chosen = posts[:5] or [doc for doc in candidates if not doc['published_date']][:3]
        if not chosen:
            sources = [{'number': i, 'title': label, 'url': url} for i, (label, url) in enumerate(sections, 1)]
            markers = ' '.join(f'[{source["number"]}]' for source in sources)
            return {'reply': f'앗, 지금 조건에 맞는 게시글을 확인하지 못했어요오. 해당 학교 메뉴를 열어보실 수 있어요 🎀 {markers}', 'sources': sources}
        sources = []
        lines = []
        for i, doc in enumerate(chosen, 1):
            sources.append({'number': i, **{key: doc[key] for key in ('title', 'url', 'published_date')}})
            prefix = doc['published_date'] + ' · ' if doc['published_date'] else ''
            lines.append(f'• {prefix}{doc["title"]} [{i}]')
        intro = '빼꼼! 학교 홈페이지에서 관련 자료를 찾았어요오 🎀'
        if any(doc['stale'] for doc in chosen):
            intro += '\n일부는 마지막으로 확인한 자료예요.'
        return {'reply': intro + '\n\n' + '\n'.join(lines),
                'sources': sources, 'school_checked_at': min(doc['checked_at'] for doc in chosen)}
