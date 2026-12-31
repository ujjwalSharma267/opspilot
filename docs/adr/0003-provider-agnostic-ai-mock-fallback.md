# ADR 0003: Provider-Agnostic AI Layer with Deterministic Mock Fallback

- **Status:** Accepted
- **Date:** 2026-12-31

## Context
Reviewers must be able to run OpsPilot end to end with zero API keys or spend, while supporting a real LLM provider (Google Gemini) safely when configured.

## Decision
Define an `LLMProvider` Protocol with `MockProvider` (default in Compose) and `GeminiProvider` (REST `generateContent` via `httpx` with structured `responseSchema`). Enforce input caps (`12_000` chars), `<` delimiter escaping, output Pydantic validation, `12s` timeouts mapped to HTTP `502`, token/cost logging, and an optional async `BackgroundTasks` job endpoint (`POST .../ai-summary/jobs`).

## Consequences
- **Positive:** Swapping providers requires one new adapter; prompt-injection risk is bounded; reviewers never need paid keys; no Redis/Celery worker required for background drafts.
- **Negative:** In-process AI job store resets on restart and is not shared across multiple backend replicas (use a queue + persistent store in production).
