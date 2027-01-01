Rol: devops · Fecha: 2027-01-01T01:57:42Z · Sesión: c357b2f0-bd8b-48fe-9bf3-525251fe81a7 · Estado: LISTO

# INFRA-1922 · C1 · Línea base (antes de tocar nada)

Medido en vivo con el kubeconfig de la sesión (`kubectl` context `sesiones`), antes de ningún cambio:

```
$ kubectl get application -n argocd litellm-canary -o jsonpath='{.spec.project}'
default
$ kubectl get appproject -n argocd default -o jsonpath='{.spec.destinations}{.spec.clusterResourceWhitelist}'
[{"namespace":"*","server":"*"}][{"group":"*","kind":"*"}]
```

- `litellm-canary` está en el AppProject `default`.
- `default` admite cualquier destino (`*/*`) y cualquier recurso de clúster (`*/*`).
- Recuento en vivo: 147 Applications; proyectos distintos de `default`: company-crm y dgx-messages (1 Application cada uno); el resto en `default`.
- `litellm-canary` sincroniza desde `https://github.com/pocharlies-org/k8s-litellm-pocharlies`, rama `gate/canary`, path `k8s-canary`, destino `litellm`; estado Synced/Healthy.
- Regla C4 hoy: ruleset 29465460 (`gate-imagen-required`) sobre `refs/heads/main` exige el check `gate-imagen (Claude CLI + Codex, canario vs produccion)` SIN `integration_id`; no hay regla que exija revisión de `.github/workflows/`.

El objetivo (falla hoy): `litellm-canary` en su AppProject con destinos y tipos acotados, `default` sin `*` para repos con token de escritura.
