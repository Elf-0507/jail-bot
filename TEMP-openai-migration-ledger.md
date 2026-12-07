Current status (2026-12-08): superseded by the user-requested return to Gemini Flash-Lite. Runtime OpenAI calls were removed; existing credentials were not deleted or used. The following ledger is historical evidence of the earlier OpenAI migration.

# OpenAI API migration ledger
Date: 2026-12-08 (Asia/Seoul)
Application: Elf-0507/jail-bot, Flask on Render at jeilbot.kro.kr.
Scope: implementation explicitly requested: "일단 chatgpt api로 연결해줘".
Credential decision: user selected secure new-key creation, selected jeilbot / Personal / Default project, and approved a local env file outside the served Flask directory. No secret is committed.
Selected route: direct OpenAI Responses REST API; default gpt-6-luna, configurable OPENAI_MODEL.
Stage: one approved provider replacement covering both general/school text and image-prompt translation. Keep the existing UI, persona, source citations, direct NEIS route and Pollinations rendering. No Sites migration was requested in this step.
Live verification: key setup verification reached OpenAI but returned HTTP 429 credit_balance_exhausted / insufficient_quota. No successful generated answer or paid purchase is claimed.
Retention: preserve single-request stateless operation; store:false is set and is not a Zero Data Retention guarantee. Existing server message logs are unchanged. No server-side response-ID chain, chat persistence, new residency setting or billing tier is introduced.

## Capability assessment
Every heading of responses-api-guidance.md was reviewed. Supported features do not imply they are in the approved product scope.

| Guidance | Applicability and support | Decision and evidence |
|---|---|---|
| Model Selection | Applicable; gpt-6-luna supports Responses, text, reasoning none and medium verbosity | Default chosen for low cost interactive school chat; explicit OPENAI_MODEL override; official model page below |
| Instruction File Naming | No instruction-file migration | Preserve files and persona text |
| Migrate from Chat Completions to Responses | Provider migration applicable; no Chat Completions existed | Direct Responses replaces Gemini REST for both text paths; existing generate_content boundary and response fields remain |
| Streaming | Existing frontend consumes one JSON reply | Preserve buffered HTTP; SSE is outside requested provider replacement |
| WebSocket Mode | No persistent connection, tools loop or multiplexed work | Not applicable; retain HTTP |
| Data Privacy / Zero Data Retention | Existing single-request integration | store:false; no ZDR guarantee or account retention-policy change |
| Data Privacy / Data Residency | No regional endpoint requirement provided | Preserve existing host; OpenAI account/project residency not verified or modified |
| Processing Tiers | Interactive low-cost text; no batch/background jobs | Standard/default; no premium tier or billing-account changes |
| Prompt Caching / Keys | gpt-6 default; repeated developer persona | No new cache key needed |
| Prompt Caching / Extended Retention | No earlier model default; no request for extended retention | Not applicable; no extended cache retention |
| Prompt Caching / Explicit Breakpoints | Supported on gpt-6 per current Responses schema | Stable persona input_text marks explicit breakpoint; implicit caching otherwise unchanged; unit checked, live blocked by credits |
| Prompt Caching / Diagnostics | No stored/completed response IDs in current stateless app | No suitable comparison_response_id; no new response storage |
| State Management | Existing app is stateless except NEIS pending lookup | Preserve no model history or response-ID chain; persona resent per request |
| Reasoning / Encrypted Items | No multi-turn reasoning or tool items replayed | Not applicable to existing single-turn route |
| Reasoning / Effort | Low latency interactive text, gpt-6 supports none | Explicit none on gpt-6; omit unsupported gpt-6 options for alternate older model overrides |
| Reasoning / Preservation | No replayed model history | Not applicable |
| Reasoning / Summaries and Preambles | No reasoning UI or model tool loop | No exposed reasoning; parse only assistant output_text |
| Verbosity | Existing persona asks question-sized answers and clear explanations | Explicit medium on gpt-6, keep persona unchanged |
| Maximum Output Tokens | Existing cap 4096 | Preserve 4096; label an incomplete answer instead of silently claiming completion |
| Assistant Message Phases | No assistant history persisted or replayed | Not applicable; consume final assistant message output_text |
| Context Compaction | No growing history | Not applicable |
| Structured Outputs | End user needs unrestricted Korean text | No output JSON schema; keep existing application JSON wrapper |
| Tools / Choice | Existing NEIS lookup is deterministic application logic | Keep NEIS outside LLM; no new model tools |
| Tools / Search and Additional Tools | No model tool catalog | Not applicable |
| Tools / Parallel Calls | No model-selected calls | Not applicable; preserve application order |
| Tools / Programmatic Calls | No code execution or agent tool loop | Not applicable |
| Tools / Model-Aligned Interfaces | No custom agent harness/tool interface redesign | Not applicable |

## Workflows and tests
- General and school text: app.generate_content -> OpenAIChat -> POST api.openai.com/v1/responses.
- Image prompt translation: same OpenAI route; Pollinations image URL contract retained.
- Meals/timetables: NeisLive before model route, no OpenAI key needed.
- Errors: distinguish missing key, authentication, exhausted billing credits, rate limits, model access, timeout, refusal, incomplete output, malformed/empty response; never publish provider error text or credentials.
- Tests: python -m unittest discover: 26 passing after migration. Tests cover both app routes, instructions, source retrieval, NEIS bypass, request headers/body/options, compatible overrides, billing-vs-rate errors, bounded timeout, no credential leakage and incomplete output.
- Production configuration: user explicitly approved sending the generated key to Render; OPENAI_API_KEY saved and environment-triggered deployment dep-dcbdahrrjlhs73crr9r0 reached Live on commit e29c1a37bd024b7f98223b5a1a3600bb1d26e7e3. Browser smoke test reached the OpenAI billing-limit error; plaintext key never appeared in output.
- Pending: account credit availability and a successful live generated answer. No billing transaction was performed.
- Later optional features: conversation memory/streaming are not part of this provider replacement.

## Official sources checked
- https://developers.openai.com/api/docs/quickstart
- https://developers.openai.com/api/docs/models/gpt-6-luna
- https://developers.openai.com/api/docs/guides/text
- https://developers.openai.com/api/reference/resources/responses/methods/create

