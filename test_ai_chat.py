import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import requests
from gemini_chat import GeminiChat, GeminiError
import app as bot


class ChatTests(unittest.TestCase):
    def test_general_conversation(self):
        with patch.object(bot.neis_live, 'answer', return_value=None), \
             patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
             patch.object(bot.model, 'generate_content', return_value=SimpleNamespace(text='안녕하세요오~!')):
            result = bot.app.test_client().post('/chat', json={'message': '안녕'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['reply'], '안녕하세요오~!')

    def test_safe_failure_codes(self):
        for code, (status, _) in bot.AI_FAILURES.items():
            with self.subTest(code=code), \
                 patch.object(bot.neis_live, 'answer', return_value=None), \
                 patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
                 patch.object(bot.model, 'generate_content', side_effect=GeminiError(code)):
                result = bot.app.test_client().post('/chat', json={'message': '안녕'})
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.json['error_code'], code)


class GeminiClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'GOOGLE_API_KEY': 'private-key', 'GEMINI_API_KEY': '', 'GEMINI_MODEL': 'gemini-3.1-flash-lite'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = GeminiChat('제일콩 말투')

    @staticmethod
    def response(payload, status=200):
        return Mock(status_code=status, json=Mock(return_value=payload))

    def test_success_keeps_system_instruction_and_bounds_timeout(self):
        payload = {'candidates': [{'content': {'parts': [{'text': 'hidden', 'thought': True}, {'text': '안녕!'}]}}]}
        with patch('gemini_chat.requests.post', return_value=self.response(payload)) as post:
            self.assertEqual(self.client.generate_content('인사해줘').text, '안녕!')
        call = post.call_args
        self.assertNotIn('private-key', call.args[0])
        self.assertEqual(call.kwargs['headers']['x-goog-api-key'], 'private-key')
        self.assertEqual(call.kwargs['timeout'], (3, 8))
        self.assertEqual(call.kwargs['json']['systemInstruction']['parts'][0]['text'], '제일콩 말투')
        self.assertEqual(call.kwargs['json']['contents'][0]['parts'][0]['text'], '인사해줘')

    def test_missing_key_fails_before_network_and_alias_is_supported(self):
        with patch.dict(os.environ, {'GOOGLE_API_KEY': '', 'GEMINI_API_KEY': ''}), patch('gemini_chat.requests.post') as post:
            with self.assertRaises(GeminiError) as caught:
                self.client.generate_content('안녕')
            self.assertEqual(caught.exception.code, 'ai_key_missing')
            post.assert_not_called()
        payload = {'candidates': [{'content': {'parts': [{'text': '안녕'}]}}]}
        with patch.dict(os.environ, {'GOOGLE_API_KEY': '', 'GEMINI_API_KEY': 'alias-key'}), \
             patch('gemini_chat.requests.post', return_value=self.response(payload)) as post:
            self.client.generate_content('안녕')
            self.assertEqual(post.call_args.kwargs['headers']['x-goog-api-key'], 'alias-key')

    def test_provider_errors_are_distinct_and_sanitized(self):
        cases = [(400, 'API_KEY_INVALID', 'ai_auth_error'), (403, '', 'ai_auth_error'),
                 (404, '', 'ai_model_unavailable'), (429, '', 'ai_quota_exceeded'),
                 (500, '', 'ai_unavailable')]
        for status, reason, code in cases:
            response = self.response({'error': {'message': 'private-key', 'details': [{'reason': reason}]}}, status)
            with self.subTest(code=code), patch('gemini_chat.requests.post', return_value=response):
                with self.assertRaises(GeminiError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn('private-key', str(caught.exception))

    def test_service_outage_uses_another_model_and_remembers_cooldown(self):
        success = self.response({'candidates': [{'content': {'parts': [{'text': '반가워요!'}]}}]})
        outage = self.response({'error': {'message': 'private-key'}}, 503)
        with patch('gemini_chat.requests.post', side_effect=[outage, success, success]) as post:
            self.assertEqual(self.client.generate_content('안녕').text, '반가워요!')
            self.assertIn('gemini-3.1-flash-lite', post.call_args_list[0].args[0])
            self.assertIn('gemini-3.5-flash-lite', post.call_args_list[1].args[0])
            self.client.generate_content('또 안녕')
            self.assertIn('gemini-3.5-flash-lite', post.call_args_list[2].args[0])

    def test_quota_and_auth_failures_are_not_retried(self):
        for status in (403, 429):
            with self.subTest(status=status), patch('gemini_chat.requests.post', return_value=self.response({'error': {}}, status)) as post:
                with self.assertRaises(GeminiError):
                    self.client.generate_content('안녕')
                self.assertEqual(post.call_count, 1)

    def test_timeout_and_blocked_or_empty_output(self):
        with patch('gemini_chat.requests.post', side_effect=requests.Timeout('private-key')):
            with self.assertRaises(GeminiError) as caught:
                self.client.generate_content('안녕')
            self.assertEqual(caught.exception.code, 'ai_timeout')
        for payload, code in [({'promptFeedback': {'blockReason': 'SAFETY'}}, 'ai_response_blocked'),
                              ({'candidates': [{'finishReason': 'SAFETY'}]}, 'ai_response_blocked'),
                              ({'candidates': [{'content': {}}]}, 'ai_empty_response')]:
            with self.subTest(code=code), patch('gemini_chat.requests.post', return_value=self.response(payload)):
                with self.assertRaises(GeminiError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)


if __name__ == '__main__':
    unittest.main()

