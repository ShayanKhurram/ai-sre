# shoplite-gitops

Deployment manifests for ShopLite. Argo CD watches the `main` branch: merging a change here
deploys it. Application code lives elsewhere.

- `apps/shoplite/`: Helm chart. `values.yaml` holds image tags, configuration and resources;
  `values-local.yaml` and `values-azure.yaml` are per-environment overlays.
- `argocd/`: Argo CD Application manifests.

Secrets are never stored in git. They are created in the cluster at bootstrap.
