# Decisions and deviations from plan.md

## Phase 0

| # | Decision | Reason |
|---|---|---|
| 1 | Cluster, guard and lint logic is Python in `scripts/`; the Makefile only calls it. Added `scripts/`, `tests/` and `k3d/` to the §4 layout. | The dev machine is Windows and CI is Linux. One implementation behaves the same on both. |
| 2 | Scripts call `kubectl()` / `helm()` from `scripts/kube_guard.py`, which verify the context, pin it on the command line and reject flags that retarget the command. | Stronger than a one-time check (§15.3): switching context mid-script cannot redirect a command. |
| 3 | An unset `ALLOWED_KUBE_CONTEXTS` uses the default; set but empty allows nothing. | Fail closed. |
| 4 | Helm 4.3.2 (current winget release), also pinned in CI. | The plan names no version. Chart compatibility is first exercised in Phases 1–2; fall back to Helm 3 if a chart fails. |
| 5 | k3s image pinned to `v1.35.5-k3s1`; Traefik disabled. | Reproducible clusters and less memory use. Ingress is only planned for Azure. |
| 6 | Local registry is `127.0.0.1:5001` from the host and `aisre-registry:5000` inside the cluster. | Bound to loopback only. |
| 7 | mypy strict mode is written out as individual flags for the §15.9 modules. | mypy does not accept `strict = true` per module. |
| 8 | Ruff excludes `*.md`. | Newer Ruff formats code blocks in Markdown and would rewrite `plan.md`. |
| 9 | `dashboard/` is a minimal TypeScript package and `images.yml` is a manual-only placeholder. | CI can lint and type-check now. Next.js arrives in Phase 7, ACR builds in Phase 10. |
| 10 | `kubeconform` is not in CI yet. | There are no manifests until Phase 1. |
| 11 | In `.env.example`, inline comments were moved to their own lines. | Some dotenv parsers read an inline comment after an empty value as the value. |

## To settle later
- Phase 5: `DATABASE_URL` in §17 uses port 5432, which another project on this dev machine already
  uses (8000 is taken too). Use a different local port.
