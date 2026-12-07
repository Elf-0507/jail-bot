"""OpenAI Responses transport; server credentials never enter API responses."""
import os
import re
from types import SimpleNamespace
import requests


class AIError(Exception):
    def __init__(self, code, diagnostic='provider_error'):
        self.code = code
        self.diagnostic = diagnostic
        super().__init__(code)


class OpenAIChat:
    def __init__(self, system_instruction):
        self.system_instruction = system_instruction

    def generate_content(self, prompt):
        key = os.environ.get('OPENAI_API_KEY', '').strip()
        if not key:
            raise AIError('ai_key_missing')
        model = os.environ.get('OPENAI_MODEL', 'gpt-6-luna').strip()
        if not re.fullmatch(r'[a-zA-Z0-9._:-]+', model):
            raise AIError('ai_model_unavailable')
        developer_text = {'type': 'input_text', 'text': self.system_instruction}
        body = {
            'model': model,
            'input': [
                {'role': 'developer', 'content': [developer_text]},
                {'role': 'user', 'content': prompt},
            ],
            'max_output_tokens': 4096,
            'store': False,
        }
        if model.startswith('gpt-6'):
            body['reasoning'] = {'effort': 'none'}
            body['text'] = {'verbosity': 'medium'}
            developer_text['prompt_cache_breakpoint'] = {'mode': 'explicit'}
        try:
            response = requests.post(
                'https://api.openai.com/v1/responses',
                headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
                json=body,
                timeout=(3, 20),
            )
        except requests.Timeout:
            raise AIError('ai_timeout', 'network_timeout') from None
        except requests.RequestException:
            raise AIError('ai_unavailable', 'network_error') from None
        try:
            payload = response.json()
        except ValueError:
            raise AIError('ai_unavailable', 'invalid_json') from None
        if not isinstance(payload, dict):
            raise AIError('ai_unavailable', 'invalid_response')
        if response.status_code >= 400:
            error = payload.get('error')
            error = error if isinstance(error, dict) else {}
            provider_code = error.get('code')
            if provider_code in ('insufficient_quota', 'credit_balance_exhausted', 'billing_hard_limit_reached', 'billing_not_active') or error.get('type') == 'insufficient_quota':
                code = 'ai_billing_error'
            else:
                code = {400: 'ai_request_rejected', 401: 'ai_auth_error', 403: 'ai_auth_error',
                        404: 'ai_model_unavailable', 408: 'ai_timeout',
                        429: 'ai_quota_exceeded', 504: 'ai_timeout'}.get(response.status_code, 'ai_unavailable')
            raise AIError(code, f'upstream_http_{response.status_code}')
        if payload.get('status') == 'failed' or payload.get('error'):
            raise AIError('ai_unavailable', 'response_failed')
        output = payload.get('output')
        if not isinstance(output, list):
            raise AIError('ai_empty_response')
        texts = []
        for item in output:
            if not isinstance(item, dict) or item.get('type') != 'message' or item.get('role') != 'assistant':
                continue
            for part in item.get('content', []):
                if not isinstance(part, dict):
                    continue
                if part.get('type') == 'refusal':
                    raise AIError('ai_response_blocked')
                if part.get('type') == 'output_text' and isinstance(part.get('text'), str):
                    texts.append(part['text'])
        text = '\n'.join(texts).strip()
        if not text:
            raise AIError('ai_empty_response')
        if payload.get('status') == 'incomplete':
            if payload.get('incomplete_details', {}).get('reason') == 'content_filter':
                raise AIError('ai_response_blocked')
            text += '\n\n앗, 답변이 길어 여기서 끊겼어요오…! 궁금한 부분을 나눠서 톡 물어봐 주세요 🎀'
        elif payload.get('status') != 'completed':
            raise AIError('ai_unavailable', 'response_not_completed')
        return SimpleNamespace(text=text)

