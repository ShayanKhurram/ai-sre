# AI On-Call Engineer

An AI agent that investigates Kubernetes incidents with read-only tools, proposes one fix, waits for
a human to approve it, then checks that the system recovered. See [`plan.md`](plan.md).

**Status:** Phase 1 done: ShopLite runs on k3d, deployed by Argo CD from
[`shoplite-gitops`](https://github.com/ShayanKhurram/shoplite-gitops).

## Local setup

Requires Docker, k3d, kubectl, Helm, make, uv and Node 20+.

```sh
make setup          # Python and dashboard dependencies
make cluster-up     # k3d cluster "aisre": 1 server, 2 agents, registry on 127.0.0.1:5001
make lint typecheck test
make bootstrap      # install Argo CD
make app-up         # build images, create secrets, deploy ShopLite, start the load generator
make smoke          # complete a checkout through the gateway
make verify-gitops  # time a deploy through git (needs push access to the GitOps repo)
make cluster-down
```
