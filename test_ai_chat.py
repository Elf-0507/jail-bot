import unittest
from types import SimpleNamespace
from unittest.mock import patch

from google.api_core import exceptions as errors
from google.auth.exceptions import DefaultCredentialsError

import app as bot


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.client = bot.app.test_client()

    def test_general_conversation_has_a_bounded_request(self):
        with patch.object(bot.neis_live, 'answer', return_value=None), \
             patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
             patch.object(bot.model, 'generate_content', return_value=SimpleNamespace(text='안녕하세요오~!')) as generate:
            result = self.client.post('/chat', json={'message': '안녕'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['reply'], '안녕하세요오~!')
        self.assertEqual(generate.call_args.kwargs['request_options'], {'timeout': 20, 'retry': None})

    def test_failures_are_distinct_and_do_not_expose_provider_secrets(self):
        cases = [
            (DefaultCredentialsError, 'ai_key_missing', 503),
            (errors.PermissionDenied, 'ai_auth_error', 503),
            (errors.ResourceExhausted, 'ai_quota_exceeded', 429),
            (errors.NotFound, 'ai_model_unavailable', 503),
            (errors.DeadlineExceeded, 'ai_timeout', 504),
            (errors.InvalidArgument, 'ai_request_rejected', 503),
            (RuntimeError, 'ai_unavailable', 503),
        ]
        for error, code, status in cases:
            with self.subTest(code=code), \
                 patch.object(bot.neis_live, 'answer', return_value=None), \
                 patch.object(bot.school_knowledge, 'context', return_value=('', [])), \
                 patch.object(bot.model, 'generate_content', side_effect=error('private-provider-secret')):
                with self.assertLogs(bot.app.logger, level='WARNING') as logs:
                    result = self.client.post('/chat', json={'message': '안녕'})
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.json['error_code'], code)
                self.assertNotIn('private-provider-secret', result.get_data(as_text=True))
                self.assertNotIn('private-provider-secret', str(logs.output))


if __name__ == '__main__':
    unittest.main()
