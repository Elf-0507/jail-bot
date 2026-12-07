"""Small Gemini REST client with bounded calls and credential-free error codes."""
import os
import re
from types import SimpleNamespace
import requests


class GeminiError(Exception):
    def __init__(self, code, diagnostic='provider_error'):
        self.code = code
        self.diagnostic = diagnostic
        super().__init__(code)


class GeminiChat:
    def __init__(self, system_instruction):
        self.system_instruction = system_instruction

    def generate_content(self, prompt):
        key = (os.environ.get('GOOGLE_API_KEY') or os.environ.get('GEMINI_API_KEY') or '').strip()
        if not key:
            raise GeminiError('ai_key_missing')
        model = os.environ.get('GEMINI_MODEL', 'gemini-3.1-flash-lite').removeprefix('models/').strip()
        if not re.fullmatch(r'[a-zA-Z0-9._-]+', model):
            raise GeminiError('ai_model_unavailable')
        try:
            response = requests.post(
                f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                headers={'x-goog-api-key': key, 'Content-Type': 'application/json'},
                json={
                    'systemInstruction': {'parts': [{'text': self.system_instruction}]},
                    'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                    'generationConfig': {'maxOutputTokens': 4096},
                },
                timeout=(5, 18),
            )
        except requests.Timeout:
            raise GeminiError('ai_timeout', 'network_timeout') from None
        except requests.exceptions.SSLError:
            raise GeminiError('ai_unavailable', 'tls_error') from None
        except requests.ConnectionError:
            raise GeminiError('ai_unavailable', 'connection_error') from None
        except requests.RequestException:
            raise GeminiError('ai_unavailable', 'request_error') from None
        # Provider errors can contain credentials or private request text. Never expose them.
        try:
            payload = response.json()
        except ValueError:
            raise GeminiError('ai_unavailable', 'invalid_json') from None
        if response.status_code >= 400:
            error = payload.get('error', {}) if isinstance(payload, dict) else {}
            reasons = {
                detail.get('reason', '') for detail in error.get('details', [])
                if isinstance(detail, dict)
            }
            if response.status_code in (401, 403) or any(reason.startswith('API_KEY_') for reason in reasons):
                raise GeminiError('ai_auth_error', f'upstream_http_{response.status_code}')
            code = {400: 'ai_request_rejected', 404: 'ai_model_unavailable',
                    429: 'ai_quota_exceeded', 504: 'ai_timeout'}.get(response.status_code, 'ai_unavailable')
            raise GeminiError(code, f'upstream_http_{response.status_code}')
        if not isinstance(payload, dict):
            raise GeminiError('ai_unavailable')
        candidates = payload.get('candidates') or []
        if not candidates:
            raise GeminiError('ai_response_blocked' if payload.get('promptFeedback', {}).get('blockReason') else 'ai_empty_response')
        candidate = candidates[0]
        if candidate.get('finishReason') in ('SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII', 'IMAGE_SAFETY'):
            raise GeminiError('ai_response_blocked')
        text = ''.join(part.get('text', '') for part in candidate.get('content', {}).get('parts', [])
                       if isinstance(part, dict) and not part.get('thought')).strip()
        if not text:
            raise GeminiError('ai_empty_response')
        return SimpleNamespace(text=text)

