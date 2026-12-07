"""Gemini Flash-Lite chat with bounded retries and safe provider diagnostics."""
import os
import random
import re
import time
from types import SimpleNamespace
import requests


class AIError(Exception):
    def __init__(self, code, diagnostic='provider_error'):
        self.code = code
        self.diagnostic = diagnostic
        super().__init__(code)


class GeminiChat:
    def __init__(self, system_instruction):
        self.system_instruction = system_instruction
        self.primary_retry_after = 0

    @staticmethod
    def model_name(value):
        value = value.strip().removeprefix('models/')
        if not re.fullmatch(r'gemini-[a-zA-Z0-9._-]*flash-lite(?:-[a-zA-Z0-9._-]+)?', value):
            raise AIError('ai_model_unavailable', 'flash_lite_model_required')
        return value

    def generate_content(self, prompt):
        key = (os.environ.get('GOOGLE_API_KEY') or os.environ.get('GEMINI_API_KEY') or '').strip()
        if not key:
            raise AIError('ai_key_missing')
        primary = self.model_name(os.environ.get('GEMINI_MODEL', 'gemini-3.1-flash-lite'))
        fallback_value = os.environ.get('GEMINI_FALLBACK_MODEL', 'gemini-3.5-flash-lite').strip()
        fallback = self.model_name(fallback_value) if fallback_value else primary
        models = [primary, fallback]
        if fallback != primary and time.monotonic() < self.primary_retry_after:
            models = [fallback, fallback]
        deadline = time.monotonic() + 22
        for index, model in enumerate(models):
            remaining = deadline - time.monotonic()
            if remaining < 4:
                raise AIError('ai_timeout', 'network_timeout')
            timeout = (3, min(8 if index == 0 else 18, remaining - 3))
            try:
                result = self._request(prompt, key, model, timeout)
                if index and model != primary:
                    self.primary_retry_after = time.monotonic() + 60
                return result
            except AIError as error:
                recoverable = error.diagnostic in {
                    'upstream_http_500', 'upstream_http_502', 'upstream_http_503',
                    'upstream_http_504', 'upstream_http_404', 'network_timeout',
                }
                # Credentials, exhausted quotas and safety blocks never trigger retries.
                if index or not recoverable:
                    raise
                time.sleep(min(0.5 + random.uniform(0, 0.2), max(0, deadline - time.monotonic() - 4)))

    def _request(self, prompt, key, model, timeout):
        try:
            response = requests.post(
                f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                headers={'x-goog-api-key': key, 'Content-Type': 'application/json'},
                json={
                    'systemInstruction': {'parts': [{'text': self.system_instruction}]},
                    'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                    'generationConfig': {'maxOutputTokens': 4096},
                },
                timeout=timeout,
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
            details = error.get('details', [])
            details = details if isinstance(details, list) else []
            reasons = [detail.get('reason', '') for detail in details if isinstance(detail, dict)]
            if response.status_code in (401, 403) or any(isinstance(reason, str) and reason.startswith('API_KEY_') for reason in reasons):
                code = 'ai_auth_error'
            else:
                code = {400: 'ai_request_rejected', 402: 'ai_billing_error', 404: 'ai_model_unavailable',
                        429: 'ai_quota_exceeded', 503: 'ai_provider_busy', 504: 'ai_timeout'}.get(response.status_code, 'ai_unavailable')
            raise AIError(code, f'upstream_http_{response.status_code}')
        candidates = payload.get('candidates')
        if not isinstance(candidates, list) or not candidates:
            feedback = payload.get('promptFeedback')
            blocked = isinstance(feedback, dict) and feedback.get('blockReason')
            raise AIError('ai_response_blocked' if blocked else 'ai_empty_response')
        candidate = candidates[0]
        if not isinstance(candidate, dict):
            raise AIError('ai_empty_response')
        if candidate.get('finishReason') in ('SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII', 'IMAGE_SAFETY'):
            raise AIError('ai_response_blocked')
        content = candidate.get('content')
        parts = content.get('parts', []) if isinstance(content, dict) else []
        text = ''.join(part['text'] for part in parts if isinstance(part, dict)
                       and isinstance(part.get('text'), str) and not part.get('thought')).strip()
        if not text:
            raise AIError('ai_empty_response')
        if candidate.get('finishReason') == 'MAX_TOKENS':
            text += '\n\n앗, 답변이 길어 여기서 끊겼어요오…! 궁금한 부분을 나눠서 톡 물어봐 주세요 🎀'
        return SimpleNamespace(text=text)

