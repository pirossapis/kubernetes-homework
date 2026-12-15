# gzbj1qhw Helm chart

Kétrétegű webalkalmazás: Nginx frontend + Python backend + HPA + terhelésgenerátor.

## Telepített erőforrások

| Sablon | Erőforrás |
|---|---|
| `python-deployment.yaml` | Deployment `python-backend` |
| `python-service.yaml` | ClusterIP Service `python-backend` |
| `python-hpa.yaml` | HPA `python-hpa` (autoscaling/v2, CPU) |
| `nginx-deployment.yaml` | Deployment `nginx-frontend` |
| `nginx-service.yaml` | NodePort Service `nginx-frontend` |
| `nginx-configmap.yaml` | ConfigMap `nginx-config` (nginx konfiguráció + HTML) |
| `load-generator-deployment.yaml` | Deployment `python-load-generator` (ugyanaz az image, `APP_MODE=load-generator`) |
| `load-generator-configmap.yaml` | ConfigMap `load-generator-config` |

A namespace-t nem a chart kezeli, hanem a `helm ... --create-namespace` kapcsoló.

## Fontosabb értékek (`values.yaml`)

| Érték | Alapérték |
|---|---|
| `python.image.repository` / `python.image.tag` | `pirossapis/python-homework` / `1.0` |
| `python.replicas` | `2` |
| `python.service.port` (RandomPort-1) | `8591` |
| `python.resources.*` | req 100m / 128Mi, limit 500m / 256Mi |
| `hpa.minReplicas` / `hpa.maxReplicas` | `2` / `5` |
| `hpa.targetCPUUtilizationPercentage` | `50` |
| `nginx.replicas` | `1` |
| `nginx.service.nodePort` (RandomPort-2) | `30244` |
| `nginx.resources.*` | req 50m / 64Mi, limit 250m / 128Mi |
| `loadGenerator.replicas` | `1` |
| `loadGenerator.resources.*` | req 50m / 64Mi, limit 200m / 128Mi |
| `loadGenerator.config.requestInterval` | `1` |
| `loadGenerator.config.computeDuration` | `5` |
| `loadGenerator.config.concurrentRequests` | `3` |

## Használat

```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace gzbj1q
./deploy.sh                                   # telepítés / frissítés
./deploy.sh --set loadGenerator.config.requestInterval=2
helm uninstall webapp -n gzbj1q
```

## Megjegyzések

- A ConfigMapok tartalmának hash-e a Deploymentek Pod sablonjában (`checksum/config`) is szerepel, ezért
  a ConfigMap változása után a Podok a `helm upgrade` során automatikusan újraindulnak.
- A `files/index.html` az `nginx/index.html` másolata; a `deploy.sh` minden futáskor szinkronizálja.
- A `files/nginx.conf.tpl` Helm-sablon (a backend Service portja a `values.yaml`-ból jön).
- A `python.replicas` értéket a `helm upgrade` visszaírja, de a HPA a futás közben felülbírálja.
