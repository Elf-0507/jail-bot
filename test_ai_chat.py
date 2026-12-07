import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import requests
from gemini_chat import GeminiChat, AIError
import app as bot


def payload(text='반가워요오~!', finish='STOP'):
    return {'candidates': [{'finishReason': finish, 'content': {'parts': [
        {'text': 'private reasoning', 'thought': True}, {'text': text},
    ]}}]}


class ChatTests(unittest.TestCase):
    def test_general_conversation(self):
        with patch.object(bot.neis_live, 'answer', return_value=None), \
             patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
             patch.object(bot.model, 'generate_content', return_value=SimpleNamespace(text='안녕하세요오~!')):
            result = bot.app.test_client().post('/chat', json={'message': '안녕'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['reply'], '안녕하세요오~!')
        self.assertIsInstance(bot.model, GeminiChat)

    def test_safe_failure_codes(self):
        for code, (status, _) in bot.AI_FAILURES.items():
            with self.subTest(code=code), \
                 patch.object(bot.neis_live, 'answer', return_value=None), \
                 patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
                 patch.object(bot.model, 'generate_content', side_effect=AIError(code)):
                result = bot.app.test_client().post('/chat', json={'message': '안녕'})
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.json['error_code'], code)

    def test_both_model_workflows_only_call_gemini(self):
        response = Mock(status_code=200, json=Mock(return_value=payload()))
        with patch.dict(os.environ, {'GOOGLE_API_KEY': 'google-private', 'OPENAI_API_KEY': 'openai-private'}), \
             patch('gemini_chat.requests.post', return_value=response) as post:
            for message in ('안녕', '하늘 그림 그려줘'):
                result = bot.app.test_client().post('/chat', json={'message': message})
                self.assertEqual(result.status_code, 200)
            for call in post.call_args_list:
                self.assertTrue(call.args[0].startswith('https://generativelanguage.googleapis.com/'))
                self.assertNotIn('Authorization', call.kwargs['headers'])
                self.assertEqual(call.kwargs['headers']['x-goog-api-key'], 'google-private')
        self.assertNotIn('openai-private', str(result.json))


class GeminiClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'GOOGLE_API_KEY': 'private-key', 'GEMINI_API_KEY': '',
                                          'GEMINI_MODEL': 'gemini-3.1-flash-lite',
                                          'GEMINI_FALLBACK_MODEL': 'gemini-3.5-flash-lite'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.sleep = patch('gemini_chat.time.sleep')
        self.sleep.start()
        self.addCleanup(self.sleep.stop)
        self.client = GeminiChat('제일콩 말투')

    @staticmethod
    def response(data, status=200):
        return Mock(status_code=status, json=Mock(return_value=data))

    def test_success_preserves_instructions_and_bounds_timeout(self):
        with patch('gemini_chat.requests.post', return_value=self.response(payload())) as post:
            self.assertEqual(self.client.generate_content('안녕').text, '반가워요오~!')
        call = post.call_args
        self.assertNotIn('private-key', call.args[0])
        self.assertEqual(call.kwargs['timeout'], (3, 8))
        self.assertEqual(call.kwargs['json']['systemInstruction']['parts'][0]['text'], '제일콩 말투')
        self.assertEqual(call.kwargs['json']['contents'][0]['parts'][0]['text'], '안녕')

    def test_missing_key_and_non_flash_lite_make_no_call(self):
        for env, code in [({'GOOGLE_API_KEY': '', 'GEMINI_API_KEY': ''}, 'ai_key_missing'),
                          ({'GEMINI_MODEL': 'gemini-3.1-pro'}, 'ai_model_unavailable')]:
            with self.subTest(code=code), patch.dict(os.environ, env), patch('gemini_chat.requests.post') as post:
                with self.assertRaises(AIError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)
                post.assert_not_called()
        with patch.dict(os.environ, {'GOOGLE_API_KEY': '', 'GEMINI_API_KEY': 'alias-key'}), \
             patch('gemini_chat.requests.post', return_value=self.response(payload())) as post:
            self.client.generate_content('안녕')
            self.assertEqual(post.call_args.kwargs['headers']['x-goog-api-key'], 'alias-key')

    def test_failover_and_cooldown_after_success(self):
        outage = self.response({'error': {'message': 'private-key'}}, 503)
        success = self.response(payload())
        with patch('gemini_chat.requests.post', side_effect=[outage, success, success]) as post:
            self.client.generate_content('안녕')
            self.client.generate_content('또 안녕')
        self.assertIn('gemini-3.1-flash-lite', post.call_args_list[0].args[0])
        self.assertIn('gemini-3.5-flash-lite', post.call_args_list[1].args[0])
        self.assertIn('gemini-3.5-flash-lite', post.call_args_list[2].args[0])

    def test_both_outages_remain_unavailable_and_do_not_activate_openai(self):
        outage = self.response({'error': {'message': 'private-key'}}, 503)
        with patch('gemini_chat.requests.post', return_value=outage) as post:
            with self.assertRaises(AIError) as caught:
                self.client.generate_content('안녕')
        self.assertEqual(caught.exception.code, 'ai_provider_busy')
        self.assertEqual(post.call_count, 2)
        self.assertEqual(self.client.primary_retry_after, 0)
        self.assertNotIn('private-key', str(caught.exception))

    def test_auth_quota_and_blocks_are_never_retried(self):
        cases = [(400, {'error': {'details': [{'reason': 'API_KEY_INVALID'}]}}, 'ai_auth_error'),
                 (403, {'error': {}}, 'ai_auth_error'),
                 (429, {'error': {}}, 'ai_quota_exceeded'),
                 (200, {'promptFeedback': {'blockReason': 'SAFETY'}}, 'ai_response_blocked')]
        for status, data, code in cases:
            with self.subTest(code=code), patch('gemini_chat.requests.post', return_value=self.response(data, status)) as post:
                with self.assertRaises(AIError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(post.call_count, 1)

    def test_empty_malformed_and_partial_outputs(self):
        for data in ([], {}, {'candidates': [None]}):
            with self.subTest(data=data), patch('gemini_chat.requests.post', return_value=self.response(data)):
                with self.assertRaises(AIError):
                    self.client.generate_content('안녕')
        with patch('gemini_chat.requests.post', return_value=self.response(payload('일부 설명', 'MAX_TOKENS'))):
            self.assertIn('끊겼어요', self.client.generate_content('설명해줘').text)

    def test_timeout_is_bounded_and_does_not_expose_secret(self):
        with patch('gemini_chat.requests.post', side_effect=requests.Timeout('private-key')) as post:
            with self.assertRaises(AIError) as caught:
                self.client.generate_content('안녕')
        self.assertEqual(post.call_count, 2)
        self.assertEqual(caught.exception.code, 'ai_timeout')
        self.assertNotIn('private-key', str(caught.exception))


if __name__ == '__main__':
    unittest.main()

