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

## Phase 1

| # | Decision | Reason |
|---|---|---|
| 12 | Faulty builds are tagged like ordinary releases (`orders:1.1.0`, `inventory:1.1.0`), not `-bug`. The defective code is only in the Dockerfile's `faulty` target. | §6 uses a `-bug` tag, but the agent reads commit diffs, so the tag would name the root cause and inflate eval scores. |
| 13 | One parametrised Dockerfile (`shoplite/Dockerfile`) instead of one per service. | The services differ only in which directory is copied. |
| 14 | Checkout keeps its database transaction open while calling inventory and payments; the provider's base latency is 250 ms. | Without this a pool of 1 would barely be contended at 4 checkouts/s. Scenario 2 itself is verified in Phase 3. |
| 15 | `orders` also stores carts. | The gateway runs several replicas, so carts cannot live in its memory. |
| 16 | `/readyz` does not check Postgres, Redis or other services. | Failing readiness would remove pods from the Service and hide errors such as "connection refused" (scenarios 5, 6). |
| 17 | Simple StatefulSets for Postgres and Redis, not Bitnami charts. | Smaller, and no dependency on Bitnami's changing image distribution. |
| 18 | Argo CD auto-sync with `selfHeal: false`; polling every 30 s. | With self-heal, scaling Postgres to 0 (scenario 5) would be undone at once. A later commit still re-syncs. |
| 19 | App pods set `enableServiceLinks: false`. | Kubernetes set `REDIS_PORT=tcp://…` for the `redis` Service, which crashed inventory. |
| 20 | No keep-alive from k6 to the gateway, or from the gateway to orders. | A Service balances connections, so reused ones pinned load to one pod while the HPA added idle ones. |
| 21 | `sniffio` is an explicit ShopLite dependency. | `httpx` tries to import it on every request. Missing, it cost about 8 ms CPU per request (gateway: 13.3 → 5.4 ms) and held the HPA at maximum. |
| 22 | Argo CD's Redis comes from Docker Hub instead of `ecr-public.aws.com`. | The default mirror stalled for over 10 minutes from the dev network. Same image and tag. |
| 23 | Secrets are generated into the cluster by `scripts/app_secrets.py`. | `shoplite-gitops` is public. |
| 24 | k6 runs in the `chaos` namespace from `shoplite/loadgen/`, outside GitOps. | Matches §3, and keeps the load generator out of the repo the agent reads. |

## To settle later
- Phase 2: checkout p95 is between 300 and 400 ms when healthy, close to the 400 ms SLO. The
  histogram needs finer buckets there before alert thresholds are tuned.
- Phase 3: `orders` uses about 60 MiB, so scenario 4's 96 MiB limit may not cause an OOM. Measure
  under load and lower it if needed.
- Phase 3: with the default rolling update, a bad readiness probe leaves the old pod serving, so
  scenario 10 will not produce 503s. The gateway needs a different rollout strategy.
- Phase 3: the name `LEAK_MB_PER_MIN` (from §5/§6) appears in the commit diff and gives scenario 3
  away. Consider a neutral name.
- Phase 3: `shoplite-gitops` is public and its history keeps the Phase 1 setup and test commits.
- Phase 5: `DATABASE_URL` in §17 uses port 5432, which another project on this dev machine already
  uses (8000 is taken too). Use a different local port.
