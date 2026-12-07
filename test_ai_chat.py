import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import requests
from openai_chat import OpenAIChat, AIError
import app as bot


def response_payload(text='반가워요오~!', status='completed'):
    return {'status': status, 'output': [
        {'type': 'reasoning', 'summary': []},
        {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': text}]},
    ]}


class ChatTests(unittest.TestCase):
    def test_general_conversation(self):
        with patch.object(bot.neis_live, 'answer', return_value=None), \
             patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
             patch.object(bot.model, 'generate_content', return_value=SimpleNamespace(text='안녕하세요오~!')) as generate:
            result = bot.app.test_client().post('/chat', json={'message': '안녕'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['reply'], '안녕하세요오~!')
        self.assertIn('안녕', generate.call_args.args[0])

    def test_safe_failure_codes(self):
        for code, (status, _) in bot.AI_FAILURES.items():
            with self.subTest(code=code), \
                 patch.object(bot.neis_live, 'answer', return_value=None), \
                 patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
                 patch.object(bot.model, 'generate_content', side_effect=AIError(code)):
                result = bot.app.test_client().post('/chat', json={'message': '안녕'})
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.json['error_code'], code)

    def test_image_prompt_uses_the_same_openai_route(self):
        with patch.object(bot.model, 'generate_content', return_value=SimpleNamespace(text='a blue sky')) as generate:
            result = bot.app.test_client().post('/chat', json={'message': '하늘 그림 그려줘'})
        self.assertEqual(result.status_code, 200)
        self.assertIn('image.pollinations.ai/prompt/', result.json['image_url'])
        self.assertIn('하늘 그림', generate.call_args.args[0])


class OpenAIClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'OPENAI_API_KEY': 'private-key', 'OPENAI_MODEL': 'gpt-6-luna'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = OpenAIChat('제일콩 말투')

    @staticmethod
    def response(payload, status=200):
        return Mock(status_code=status, json=Mock(return_value=payload))

    def test_success_preserves_instructions_and_uses_responses(self):
        with patch('openai_chat.requests.post', return_value=self.response(response_payload())) as post:
            self.assertEqual(self.client.generate_content('안녕').text, '반가워요오~!')
        call = post.call_args
        self.assertEqual(call.args[0], 'https://api.openai.com/v1/responses')
        self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer private-key')
        self.assertEqual(call.kwargs['timeout'], (3, 20))
        body = call.kwargs['json']
        self.assertFalse(body['store'])
        self.assertEqual(body['input'][0]['content'][0]['text'], '제일콩 말투')
        self.assertEqual(body['input'][0]['content'][0]['prompt_cache_breakpoint'], {'mode': 'explicit'})
        self.assertEqual(body['input'][1]['content'], '안녕')
        self.assertEqual(body['reasoning'], {'effort': 'none'})
        self.assertEqual(body['text'], {'verbosity': 'medium'})
        self.assertEqual(body['max_output_tokens'], 4096)
        self.assertNotIn('x-goog-api-key', call.kwargs['headers'])

    def test_model_override_does_not_receive_incompatible_gpt6_options(self):
        with patch.dict(os.environ, {'OPENAI_MODEL': 'gpt-4.1-mini'}), \
             patch('openai_chat.requests.post', return_value=self.response(response_payload())) as post:
            self.client.generate_content('안녕')
        body = post.call_args.kwargs['json']
        self.assertEqual(body['model'], 'gpt-4.1-mini')
        self.assertNotIn('reasoning', body)
        self.assertNotIn('text', body)
        self.assertNotIn('prompt_cache_breakpoint', body['input'][0]['content'][0])

    def test_missing_or_invalid_config_makes_no_network_call(self):
        for env, expected in [({'OPENAI_API_KEY': ''}, 'ai_key_missing'),
                              ({'OPENAI_MODEL': '../../wrong'}, 'ai_model_unavailable')]:
            with self.subTest(env=env), patch.dict(os.environ, env), patch('openai_chat.requests.post') as post:
                with self.assertRaises(AIError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, expected)
                post.assert_not_called()

    def test_http_errors_and_billing_are_sanitized_and_not_retried(self):
        cases = [(401, {}, 'ai_auth_error'), (403, {}, 'ai_auth_error'), (404, {}, 'ai_model_unavailable'),
                 (429, {'code': 'rate_limit_exceeded'}, 'ai_quota_exceeded'),
                 (429, {'code': 'credit_balance_exhausted', 'type': 'insufficient_quota'}, 'ai_billing_error'),
                 (429, {'code': 'insufficient_quota'}, 'ai_billing_error'), (503, {}, 'ai_unavailable')]
        for status, error, code in cases:
            error = dict(error, message='private-key')
            with self.subTest(code=code), patch('openai_chat.requests.post', return_value=self.response({'error': error}, status)) as post:
                with self.assertRaises(AIError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn('private-key', str(caught.exception))
                self.assertEqual(caught.exception.diagnostic, f'upstream_http_{status}')
                self.assertEqual(post.call_count, 1)

    def test_network_and_invalid_json_are_distinct_from_credentials(self):
        for error, code in [(requests.Timeout('private-key'), 'ai_timeout'),
                            (requests.ConnectionError('private-key'), 'ai_unavailable')]:
            with patch('openai_chat.requests.post', side_effect=error):
                with self.assertRaises(AIError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn('private-key', str(caught.exception))
        invalid = Mock(status_code=200, json=Mock(side_effect=ValueError('private-key')))
        with patch('openai_chat.requests.post', return_value=invalid):
            with self.assertRaises(AIError) as caught:
                self.client.generate_content('안녕')
            self.assertEqual(caught.exception.diagnostic, 'invalid_json')

    def test_refusal_empty_failed_and_incomplete_outputs(self):
        cases = [
            ({'status': 'completed', 'output': []}, 'ai_empty_response'),
            ({'status': 'failed', 'error': {'message': 'private-key'}}, 'ai_unavailable'),
            ({'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'refusal', 'refusal': 'private-key'}]}]}, 'ai_response_blocked'),
        ]
        for payload, code in cases:
            with self.subTest(code=code), patch('openai_chat.requests.post', return_value=self.response(payload)):
                with self.assertRaises(AIError) as caught:
                    self.client.generate_content('안녕')
                self.assertEqual(caught.exception.code, code)
        partial = response_payload('일부 설명', 'incomplete')
        partial['incomplete_details'] = {'reason': 'max_output_tokens'}
        with patch('openai_chat.requests.post', return_value=self.response(partial)):
            text = self.client.generate_content('안녕').text
        self.assertIn('일부 설명', text)
        self.assertIn('끊겼어요', text)


if __name__ == '__main__':
    unittest.main()

