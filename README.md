# k8s-gitops-pocharlies

ArgoCD app-of-apps orchestrator — gestiona todos los repos del cluster k3s con prefijo k8s-*-pocharlies

## Cluster
Medido el 30-12-2026 (`kubectl get nodes`): k3s v1.36.2+k3s1.
- **Control plane**: ks5-cp-1, ks5-cp-2, ks5-cp-3 (amd64)
- **Workers**: atlantic, ubuntu (x86), sauvage (amd64); dgx3, gx10-ec3d, nvidia-dgx, garagepi-almacen, garagepi-oficina (arm64)

## GitOps
Gestionado por ArgoCD desde [k8s-gitops-pocharlies](https://github.com/pocharlies-org/k8s-gitops-pocharlies), rama `deploy/prod` (la que lee la app `root`). La rama `main` sirve los workflows reutilizables de CI/CD. Detalle en `ARCHITECTURE.md`.
