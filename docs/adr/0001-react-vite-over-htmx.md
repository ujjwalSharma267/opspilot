# ADR 0001: React (Vite + TypeScript) over HTMX/Jinja

- **Status:** Accepted
- **Date:** 2026-12-30

## Context
OpsPilot needs an internal operations UI with dashboard KPI cards, interactive Recharts visualizations, live search/filter/pagination, inline role-aware controls, and a modal AI draft preview with human-review warnings.

## Decision
Use React 18, Vite 6, TypeScript, React Router v7, TanStack Query v5, and Recharts served as static assets behind Nginx (`/api/` reverse-proxied to FastAPI).

## Consequences
- **Positive:** Compile-time type checks matching the OpenAPI contract, automatic cache invalidation after mutations, vendor chunk splitting, and strict CSP (`script-src 'self'`, `connect-src 'self'`).
- **Negative:** Adds a Node build stage and separate frontend container compared to server-rendered Jinja templates.
