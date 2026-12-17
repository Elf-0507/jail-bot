from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
from neis_live import NeisError
from school_live import CALENDAR, NEIS_CALENDAR, SchoolLive, SchoolUnavailable, board_posts, schedule_range
from sync_school import ROOT


class SchoolLiveTests(unittest.TestCase):
    def setUp(self):
        self.school = SchoolLive()
        self.today = date(2026, 12, 31)
        self.archive = SimpleNamespace(
            collected_at='2026-11-22T23:24:00+09:00',
            documents=[{'category': '학사일정', 'calendar_month': '2026-12',
                        'title': '12월 일정', 'url': CALENDAR,
                        'text': '2026/12/30 ~ 2027-01-02: 학교 일정'}],
        )

    def test_next_month_and_week_include_year_boundary(self):
        self.assertEqual(schedule_range('다음 달 일정', self.today), (date(2027, 1, 1), date(2027, 1, 31)))
        self.assertEqual(schedule_range('이번 주 일정', self.today), (date(2026, 12, 28), date(2027, 1, 3)))
        self.assertEqual(schedule_range('이번 주 일요일 행사', self.today), (date(2027, 1, 3), date(2027, 1, 3)))

    def test_calendar_includes_overlapping_event_and_filters_explicit_grade(self):
        rows = [(date(2026, 12, 30), date(2027, 1, 2), '방학'),
                (self.today, self.today, '3학년 진로 행사')]
        checked = '2026-12-31T12:00:00+09:00'
        with patch.object(self.school, '_calendar_month', return_value=(rows, checked, False, CALENDAR)):
            data = self.school.calendar_reply('이번 주 1학년 행사', self.archive, None, self.today)
        self.assertEqual(data['reply'].count('방학'), 1)
        self.assertNotIn('3학년', data['reply'])
        self.assertEqual(data['school_checked_at'], checked)
        self.assertEqual(len(data['sources']), 2)

    def test_calendar_falls_back_to_neis_and_then_labels_the_archive(self):
        class Neis:
            def fetch(self, *_):
                return [{'AA_YMD': '20261231', 'EVENT_NM': '나이스 일정'}], '2026-12-31'

        neis = Neis()
        with patch.object(self.school, '_calendar_month', side_effect=SchoolUnavailable):
            data = self.school.calendar_reply('오늘 행사', self.archive, neis, self.today)
            self.assertEqual(data['sources'][0]['url'], NEIS_CALENDAR)
            with patch.object(neis, 'fetch', side_effect=NeisError):
                data = self.school.calendar_reply('오늘 행사', self.archive, neis, self.today)
        self.assertIn('마지막으로 확인한', data['reply'])
        self.assertIn('학교 일정', data['reply'])

    def test_public_board_is_date_sorted_and_discards_attachment_and_external_links(self):
        url = ROOT + '/masanjeil-h/na/ntt/selectNttList.do?bbsId=1'
        html = '''<main class="sub_content_wb"><table>
        <tr><td><a href="/masanjeil-h/na/ntt/selectNttInfo.do?nttSn=1">고정 안내</a></td><td>2026.09.01</td></tr>
        <tr><td><a href="/masanjeil-h/na/ntt/selectNttInfo.do?nttSn=2">최신 공지</a></td><td>2026.12.09</td></tr>
        <tr><td><a href="https://other.example/selectNttInfo.do">외부</a></td><td>2026.12.31</td></tr>
        <tr><td><a href="/common/nttFileDownload.do">첨부</a></td><td>2026.12.31</td></tr>
        </table></main>'''
        docs = board_posts(html, url, '공지사항')
        self.assertEqual([doc['title'] for doc in docs], ['최신 공지', '고정 안내'])

    def test_exam_timetable_uses_school_posts_not_neis_or_gemini(self):
        notice = {'category': '평가계획', 'title': '2학기 정기시험 시간표(변경)',
                  'url': ROOT + '/masanjeil-h/na/ntt/selectNttInfo.do?nttSn=2',
                  'published_date': '2026-12-02', 'checked_at': '2026-12-17T12:00:00+09:00', 'stale': False}
        with patch.object(app.school_live, 'recent', return_value=([notice], [('평가계획', notice['url'])])), \
             patch.object(app.neis_live, 'answer') as neis, patch.object(app.model, 'generate_content') as gemini:
            data = app.app.test_client().post('/chat', json={'message': '2학기 시험 시간표 알려줘', 'speaker': 'jekongi'}).json
        self.assertIn('변경', data['reply'])
        self.assertEqual(data['speaker'], 'jekongi')
        neis.assert_not_called()
        gemini.assert_not_called()

    def test_current_dormitory_guide_precedes_old_board_posts(self):
        question = '청강학사에 면학실이 있나요?'
        (guide, guide_url), (board, board_url) = self.school.sections_for(question)
        checked = '2026-12-17T12:00:00+09:00'
        fresh_page = {'title': guide, 'url': guide_url, 'category': guide, 'published_date': '', 'text': '면학실 2실'}
        old_post = {'title': '청강학사 면학실 안내', 'url': board_url, 'category': board, 'published_date': '2023-02-02'}
        with patch.object(self.school, '_check_public'), \
             patch.object(self.school, '_section', side_effect=lambda name, _: (
                 [fresh_page] if name == guide else [old_post], checked, False
             )):
            docs, _ = self.school.recent(question)
        self.assertEqual(docs[0]['url'], guide_url)
        self.assertIn('면학실', docs[0]['text'])
