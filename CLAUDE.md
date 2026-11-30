# CLAUDE.md

AI on-call engineer for Kubernetes. The full plan is in `plan.md`; deviations are logged in
`DECISIONS.md`. The rules below summarise `plan.md` §15.

## Process
- Build one phase at a time. At the end of each, run its "Done when" checks, show the results, and
  **stop for user review**.
- Small commits with clear messages, one feature per commit.
- If the plan is wrong (chart changed, model tag or SKU missing), pick the closest working option,
  record it in `DECISIONS.md`, and tell the user.

## Hard safety rules
- **Never** run `terraform apply`/`destroy`, create Azure resources, request quota or change billing
  without an explicit "yes" in chat. `terraform plan` is fine.
- **Only touch this project's clusters.** Scripts use `scripts/kube_guard.py` (`kubectl()` /
  `helm()`), which enforces `ALLOWED_KUBE_CONTEXTS` (default `k3d-aisre,aks-aisre`).
- The agent and MCP servers never get write permissions, Secrets access or `exec`. Only the executor
  writes, and only actions in `plan.md` §10.
- The agent must never read chaos scenario files, the `chaos` namespace or ground truth. Keep them
  out of every MCP server's reach, with a test.
- Never commit secrets. `.env` is gitignored; keep `.env.example` current. Azure uses Key Vault +
  Workload Identity; CI uses OIDC federation.
- LLM calls go only through `agent/app/llm/provider.py`. Nothing is sent that has not passed through
  `redaction.py`. Never log or print `OLLAMA_API_KEY`.

## Code
- Tests ship with the code. Unit tests mock the LLM and tools; only integration tests and evals call
  the real API. The eval runner prints a cost estimate and asks before a full 45-run eval.
- Python 3.12 with uv: ruff + mypy (strict on `schemas/`, `actions/`, `redaction.py`,
  `graph/nodes/check_evidence.py`).
- TypeScript: eslint + `tsc --noEmit`. Helm: `helm lint`. Manifests: `kubeconform`.
- Keep the local stack light. If memory runs out, say so and suggest what to disable.

## Commands
`make setup` · `make cluster-up` / `cluster-down` · `make bootstrap` · `make app-up` · `make smoke` · `make lint` · `make typecheck` · `make test`

Dev machine is Windows: keep Makefile recipes portable (call `uv run python -m ...`).
