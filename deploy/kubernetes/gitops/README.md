# Argo CD bootstrap and GitOps ownership

Each region receives its own Argo CD installation and watches the same remote Git repository, but a different Kustomize overlay:

- Region A: `deploy/kubernetes/apps/overlays/region-a`
- Region B: `deploy/kubernetes/apps/overlays/region-b`

This avoids a single-region Argo CD control plane being required to keep the DR cluster's already-running application reconciled. Both controllers need independent reachability to the Git server and their own repository credentials.

The initial Argo CD install and the `AppProject`/`Application` bootstrap are imperative bootstrap operations. After bootstrap, Argo CD owns the demo application's Namespace, ServiceAccount, Deployment, Service and generated ConfigMap. Terraform owns only the local kind cluster lifecycle. Do not declare the same application resources in Terraform.

The local Argo CD install uses the standard (non-HA) manifest to keep the two-cluster laptop lab light. Production should use a supported HA topology, independent control-plane placement, SSO/RBAC, scoped projects, private repository access, signed/provenanced images and independent control-plane recovery.
