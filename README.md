# Kubernetes házi feladat – kétrétegű webalkalmazás (Nginx + Python + HPA + Helm)

Hallgató: Neptun-kód **GZBJ1Q** (namespace és chart: `gzbj1q`, `gzbj1qhw`)

Környezet: Kubernetes v1.30 (1 master + 4 worker node, containerd), metrics-server, Helm 3.

## Tartalom

1. [Alkalmazás áttekintése](#1-alkalmazás-áttekintése)
2. [Architektúra](#2-architektúra)
3. [Docker image készítése](#3-docker-image-készítése)
4. [Kubernetes telepítés](#4-kubernetes-telepítés)
5. [Terheléskeltés](#5-terheléskeltés)
6. [Erőforrás-kezelés](#6-erőforrás-kezelés)
7. [HPA](#7-hpa)
8. [Hibatűrés](#8-hibatűrés)
9. [Helm](#9-helm)
10. [Tesztelési eredmények](#10-tesztelési-eredmények)

Repó felépítése:

```
kubernetes-homework/
├── python-app/        app.py, Dockerfile, requirements.txt
├── nginx/             index.html, nginx.conf
├── k8s/               a kézi (Helm előtti) Kubernetes manifestek
├── helm/webapp/       a Helm chart (gzbj1qhw)
├── evidence/          a kísérletek nyers terminál-kimenetei
├── docs/images/       screenshotok
├── deploy.sh
└── README.md
```

---

## 1. Alkalmazás áttekintése

Az alkalmazás három komponensből áll, mind a `gzbj1q` namespace-ben:

| Komponens | Leírás |
|---|---|
| **Nginx frontend** | Hivatalos `nginx` image. Kiszolgálja a HTML oldalt, és reverse proxyként továbbítja az `/api/*` és `/health` kéréseket a Python backendnek. A konfiguráció és a HTML ConfigMapból jön. NodePort Service-en érhető el. |
| **Python backend** | Flask alkalmazás (waitress szerverrel). Végpontok: `/api/message`, `/api/info` (a Pod neve), `/api/compute` (CPU-igényes prímkeresés, max. 15 mp), `/health`. 2–5 replika, HPA szabályozza. |
| **Load generator** | **Ugyanaz a Docker image**, mint a backendé, `APP_MODE=load-generator` móddal. Egy ConfigMap paraméterei szerint rendszeresen `/api/compute` kéréseket küld a backend Service-nek. |

Az `APP_MODE` környezeti változó dönti el, hogy a konténer `server` vagy `load-generator` módban fut.

## 2. Architektúra

```mermaid
flowchart LR
    B[Böngésző / curl] -->|NodePort 30244| N
    subgraph ns[namespace: gzbj1q]
        N[Nginx frontend<br/>Deployment, 1 replika<br/>ConfigMap: nginx-config]
        S[(Service python-backend<br/>ClusterIP :8591)]
        P1[Python backend Pod]
        P2[Python backend Pod]
        P3[... max. 5 Pod]
        H[HPA python-hpa<br/>2–5 replika, CPU 50%]
        L[Python load generator<br/>Deployment, 1 replika<br/>ConfigMap: load-generator-config]
        N -->|python-backend:8591| S
        L -->|python-backend:8591| S
        S --> P1 & P2 & P3
        H -.skálázza.-> P1
    end
```

- Az Nginx és a load generator is a Service DNS nevét (`python-backend:8591`) használja, soha nem Pod IP-t.
- A load generator az Nginxet megkerülve, közvetlenül a Service-hez fordul.
- A Service port (RandomPort-1) **8591**, a NodePort (RandomPort-2) **30244**.

## 3. Docker image készítése

A Python image a `python-app/` könyvtárból épül (alap: `python:3.12-slim`, nem root felhasználó, 5000-es port). A backend és a load generator ugyanazt az image-et használja.

```bash
cd python-app
docker build --platform linux/amd64 -t pirossapis/python-homework:1.0 .
docker push pirossapis/python-homework:1.0
```

Helyi próba:

```bash
docker run --rm -p 5000:5000 pirossapis/python-homework:1.0
curl localhost:5000/api/message
```

A klaszter nodejai nem látják a fejlesztői gép image-eit, ezért az image egy nyilvános Docker Hub repóba kerül, és onnan töltik le a nodeok. A 8.2 kísérlethez készült egy `2.0` tag is (az üzenet `Hello from Python v2!`).

Mód kiválasztása:

```yaml
env:
  - name: APP_MODE
    value: "load-generator"   # vagy "server"
```

## 4. Kubernetes telepítés

A `k8s/` könyvtár a Helm előtti, kézzel alkalmazott manifesteket tartalmazza.

```bash
kubectl apply -f k8s/ns.yaml

# az Nginx ConfigMap a repó fájljaiból készült
kubectl create configmap nginx-config -n gzbj1q \
  --from-file=default.conf=nginx/nginx.conf \
  --from-file=index.html=nginx/index.html \
  --dry-run=client -o yaml > k8s/nginx-configmap.yaml

kubectl apply -f k8s/
kubectl get all -n gzbj1q
```

| Erőforrás | Név | Főbb jellemzők |
|---|---|---|
| Deployment | `python-backend` | 2 replika, readiness és liveness probe a `/health`-en, rolling update |
| Service | `python-backend` | ClusterIP, 8591 → 5000 |
| HPA | `python-hpa` | autoscaling/v2, 2–5 replika, CPU 50% |
| Deployment | `nginx-frontend` | 1 replika, a ConfigMap két fájlja `subPath`-szal becsatolva |
| Service | `nginx-frontend` | NodePort, 80 → 80, NodePort 30244 |
| ConfigMap | `nginx-config` | `default.conf` és `index.html` |
| ConfigMap | `load-generator-config` | a terhelésgenerátor paraméterei |
| Deployment | `python-load-generator` | 1 replika, `envFrom` a ConfigMapból |

Az Nginx konfiguráció és a HTML módosítása nem igényel új image-et. Mivel a fájlok `subPath`-el vannak becsatolva, a ConfigMap módosítása után a Deploymentet újra kell indítani (`kubectl rollout restart deployment/nginx-frontend -n gzbj1q`).

### Konfiguráció- és alkalmazásfrissítés

**8.1 Nginx HTML módosítása.** A ConfigMap frissítése után a futó Pod még a régi oldalt szolgálta ki, a `rollout restart` után jelent meg az új (`evidence/07-nginx-config-update.txt`):

```
== restart előtt        <h1>Kubernetes homework</h1>
== utána                <h1>Kubernetes homework v2</h1>
```

**8.2 Python frissítése (1.0 → 2.0).** A Deployment image-ét `pirossapis/python-homework:2.0`-ra cseréltem, a Kubernetes rolling update-et hajtott végre (`maxUnavailable: 0`). A frissítés közben folyamatosan hívott `/api/message` mindvégig válaszolt, a `Hello from Python!` válaszok fokozatosan váltak `Hello from Python v2!`-re (`evidence/08-python-rolling-update.txt`). A ReplicaSetek: a régi (`python-backend-8f597f899`) 0-ra csökkent, az új (`python-backend-79655c64b8`) 2 Podot futtat.

**8.3 Load generator konfiguráció.** A ConfigMap módosítása után a load generator újraindítása szükséges, mert a ConfigMapból kapott környezeti változók futó konténerben nem frissülnek (`kubectl rollout restart deployment/python-load-generator -n gzbj1q`). A hatás a 5. és 7. szekcióban látható. Helm alatt ezt a `checksum/config` annotáció automatikusan megoldja (lásd 9. szekció).

## 5. Terheléskeltés

A load generator `app.py`-beli `load-generator` módja a következő paramétereket olvassa a `load-generator-config` ConfigMapból (`envFrom`):

| Paraméter | Jelentés | Kezdeti érték |
|---|---|---|
| `BACKEND_URL` | A Python backend Service URL-je | `http://python-backend:8591` |
| `REQUEST_INTERVAL` | Várakozás két kéréscsomag között (mp) | `1` |
| `COMPUTE_DURATION` | Egy számítás hossza (mp) | `5` |
| `CONCURRENT_REQUESTS` | Párhuzamos kérések száma csomagonként | `3` |

A program `ThreadPoolExecutor`-ral küld kérést a `/api/compute` végpontra, minden kérés eredményét és a hibákat logolja, és a végtelenségig ismétel. Bármelyik paraméter hiánya induláskor hibát okoz, tehát semmi sincs a forráskódba égetve.

Terhelés módosítása:

```bash
kubectl patch configmap load-generator-config -n gzbj1q --type merge \
  -p '{"data":{"REQUEST_INTERVAL":"20","COMPUTE_DURATION":"1","CONCURRENT_REQUESTS":"1"}}'
kubectl rollout restart deployment/python-load-generator -n gzbj1q
```

### Kísérletek

| Kísérlet | `REQUEST_INTERVAL` / `COMPUTE_DURATION` / `CONCURRENT_REQUESTS` | Mért eredmény | Bizonyíték |
|---|---|---|---|
| Alacsony | 20 / 1 / 1 | `cpu: 20%/50%`, 2 replika | `evidence/02-low-load.txt` |
| Közepes | 10 / 1 / 1 | `cpu: 34%/50%`, 4 replika | `evidence/03-medium-load.txt` |
| Magas | 1 / 10 / 10 | `cpu: 365%/50%`, 5 replika | `evidence/04-high-load.txt` |

## 6. Erőforrás-kezelés

| Komponens | CPU request | CPU limit | Memória request | Memória limit |
|---|---|---|---|---|
| Python backend | 100m | 500m | 128Mi | 256Mi |
| Nginx frontend | 50m | 250m | 64Mi | 128Mi |
| Load generator | 50m | 200m | 64Mi | 128Mi |

Mérés nagy terhelés alatt (`kubectl top pods -n gzbj1q`, `evidence/04-high-load.txt`):

```
nginx-frontend-...                       1m     5Mi
python-backend-8f597f899-h2qf8         426m    26Mi
python-backend-8f597f899-qlqw8         417m    26Mi
python-backend-8f597f899-qpllt         209m    26Mi
python-backend-8f597f899-vmzpn         372m    28Mi
python-backend-8f597f899-vvwlc         402m    26Mi
python-load-generator-...                3m    25Mi
```

![CPU-fogyasztás terhelés alatt](docs/images/05-cpu-load.png)

**1. Mi a különbség a CPU request és a CPU limit között?**
A *request* az a mennyiség, amit a Pod garantáltan megkap, és amit az ütemező a node kiválasztásához használ (egy node-ra csak annyi Pod kerülhet, amennyi request-összeg belefér). A *limit* a felső korlát: ennél több CPU-időt a konténer nem használhat.

**2. Mi történik, ha egy konténer a CPU limitjénél többet akar használni?**
A kernel *throttolja* (CFS kvóta): a konténer nem áll le és nem indul újra, csak lassabban fut. A mérésben a backend Podok az 500m limit közelében (417–426m) jártak, tehát a limit adta a plafont.

**3. Mi történik, ha egy konténer túllépi a memória limitjét?**
A memória nem „szívható vissza”, ezért a kernel OOM killer megöli a konténert (`OOMKilled`, 137-es kilépési kód), a kubelet pedig újraindítja (növekszik a `RESTARTS` szám; ismétlődés esetén `CrashLoopBackOff`).

**4. Miért fontos a CPU request a HPA-nak?**
A HPA a kihasználtságot a *requesthez viszonyítva* számolja: `használat / request`. Például 417m használat 100m requestnél 417%. Request nélkül a HPA nem tudna százalékot számolni. A request értéke tehát meghatározza, hogy mennyi CPU-használatnál éri el a Pod az 50%-os célt.

**5. Melyik komponens használja a legtöbb CPU-t a magas terhelésű kísérletben?**
A **Python backend** Podok (kb. 200–430m/darab). A load generator csak HTTP kéréseket küld és várakozik (3m), az Nginx csak továbbít (1m).

## 7. HPA

A `python-hpa` (`k8s/python-hpa.yaml`, a chartban `templates/python-hpa.yaml`) a `python-backend` Deploymentet skálázza `autoscaling/v2` API-val, CPU-kihasználtság alapján:

| Paraméter | Érték |
|---|---|
| Minimum / maximum replika | 2 / 5 |
| Cél CPU-kihasználtság | 50% (a requesthez viszonyítva) |

A HPA a következő képlet szerint számol: `kívánt replikák = ceil(jelenlegi replikák × jelenlegi kihasználtság / cél)`, majd a 2–5 tartományra korlátozza. Felfelé gyorsan skáláz, lefelé alapértelmezés szerint 5 perces stabilizációs ablakkal (ezt a `describe` kimenetében a `ScaleDownStabilized` feltétel mutatja).

**A kísérlet – minimális replikaszám.** Alacsony terhelés mellett 2 replika, `cpu: 20%/50%` (`evidence/02-low-load.txt`).

**B kísérlet – felskálázás.** Magas terhelésre (`1 / 10 / 10`) a HPA 2-ről 5 replikára skálázott és ott megállt (`evidence/04-high-load.txt`):

```
python-hpa   Deployment/python-backend   cpu: 365%/50%   2   5   5
ScalingLimited  True  TooManyReplicas  the desired replica count is more than the maximum replica count
Events:
  SuccessfulRescale  New size: 3; reason: cpu resource utilization (percentage of request) above target
  SuccessfulRescale  New size: 4; reason: cpu resource utilization (percentage of request) above target
  SuccessfulRescale  New size: 5; reason: cpu resource utilization (percentage of request) above target
```

![HPA felskálázás](docs/06-hpa-scale-up.png)

A 365% azt jelenti, hogy a Podok átlagosan a request 3,65-szeresét használták, vagyis a képlet szerint jóval több mint 5 replika kellett volna. A `ScalingLimited: TooManyReplicas` mutatja, hogy a maximum (5) tartotta vissza.

**C kísérlet – visszaskálázás.** A load generator leállítása (`--replicas=0`) után a HPA a stabilizációs ablak leteltével visszaállt 2 replikára, `cpu: 1%/50%` (`evidence/05-scale-down.txt`).

![HPA visszaskálázás](docs/07-hpa-scale-down.png)

**A CPU request, a kihasználtság és a skálázás kapcsolata.** A request a viszonyítási alap: a kihasználtság = tényleges CPU-használat / request. Ha a Pod request-je 100m, akkor 50% = 50m. A HPA a Podok átlagos kihasználtságát hasonlítja a célhoz, és ahhoz igazítja a replikák számát. Nagyobb request mellett ugyanaz a terhelés kisebb százalékot adna, tehát később skálázna fel.

## 8. Hibatűrés

**8.1 Python backend Pod törlése** (`evidence/06-python-recovery.txt`). Egy Pod törlésekor a ReplicaSet azonnal újat hozott létre (`python-backend-8f597f899-t8gxp`), pár másodperc alatt `Running` lett. A törlés közben az Nginxen át küldött 15 kérésből 14 `200`, 1 darab `502` volt (az a kérés a leálló Podra érkezett). A Service a többi Podra terelte a forgalmat, tehát az alkalmazás végig elérhető maradt.

```
200 502 200 200 200 200 200 200 200 200 200 200 200 200 200
```

**8.2 Nginx Pod törlése** (`evidence/06-nginx-recovery.txt`). TODO: másold ide a kimenetet (a `000` sorozatot a `200` követi). Itt csak 1 replika van, ezért a Pod cseréje alatt rövid kiesés várható, amíg az új Pod readiness probe-ja nem sikeres.

![Pod törlése](docs/08-pod-recovery.png)

### Magyarázat

- **Deployment:** a kívánt állapotot (replikaszám, image, erőforrások, frissítési stratégia) deklarálja, ReplicaSeteket kezel, és ő hajtja végre a rolling update-et.
- **ReplicaSet:** biztosítja, hogy mindig a kívánt számú azonos Pod fusson; ha egy eltűnik, újat hoz létre.
- **Service:** stabil IP-t és DNS nevet ad a Podok egy halmazának (selector alapján), és terheléselosztást végez köztük. A Podok jönnek-mennek, a Service címe nem változik.
- **Miért nem romlik el tartósan az alkalmazás egy Pod törlésétől?** A Deployment/ReplicaSet a kívánt állapotot tartja fenn: törlés után automatikusan új Podot indít, a Service pedig addig a többi Podra küld forgalmat, az új Podot csak a readiness probe sikere után veszi fel.
- **Mi történik a HPA replikaszámával Pod törlésekor?** Semmi: a HPA a CPU-kihasználtság alapján dönt, nem a Pod-törlés miatt. A kívánt replikaszám változatlan marad (a kísérletben 3 volt előtte és utána is), a törölt Podot a ReplicaSet pótolja.

## 9. Helm

A chart: `helm/webapp/` (a `Chart.yaml`-ban `name: gzbj1qhw`). Minden alkalmazás-erőforrást tartalmaz, a beállítások a `values.yaml`-ból jönnek (image, replikák, erőforrások, HPA, NodePort, load generator paraméterei). A namespace-t a Helm `--create-namespace` kapcsolója hozza létre, nem a chart. Részletek: `helm/webapp/README.md`.

A `deploy.sh` egyetlen paranccsal telepít vagy frissít (`helm upgrade --install`), ellenőrzi a Helm meglétét, jelzi, hogy telepít vagy frissít, és a végén kiírja a release állapotát. A namespace és a release neve a `NAMESPACE` és `RELEASE` környezeti változóval felülírható (alapértékek: `gzbj1q`, `webapp`).

```bash
helm lint ./helm/webapp    # A: validálás
helm template webapp ./helm/webapp --namespace gzbj1q # B: renderelés
./deploy.sh  # C: telepítés
helm list -n gzbj1q # D: ellenőrzés
helm status webapp -n gzbj1q
helm get values webapp -n gzbj1q # E: módosítás a values.yaml-ban (pl. requestInterval), majd:
./deploy.sh
helm uninstall webapp -n gzbj1q # F: eltávolítás
```

**Telepítés.** A `./deploy.sh` az eltávolítás után újra telepítette a release-t (`Release "webapp" does not exist. Installing it now.`, `REVISION: 1`): `evidence/12-helm-reinstall.txt`.

![Helm telepítés](docs/09-helm-install.png)

**Frissítés.** A `values.yaml`-ban a `loadGenerator.config.requestInterval` értékét módosítottam, majd `./deploy.sh`. A Helm új revíziót hozott létre, és a load generator Pod **automatikusan újraindult**, mert a Deployment Pod sablonjában a ConfigMap tartalmának hash-e (`checksum/config`) is szerepel. Az új Pod logja mutatja az új értéket (`evidence/11-helm-upgrade.txt`).

![Helm frissítés](docs/10-helm-upgrade.png)

**A `helm history` megjegyzése.** A kísérletezés során néhány upgrade `failed` állapotú lett (`context deadline exceeded`, illetve megszakított `context canceled`), mert a `--wait --timeout 3m` időkorlát a terhelt, közös klaszteren lejárt. Továbbá nem másoltam át a `nginx.config` fájlt a helm/index mellé. A későbbi futások sikeresek (`Upgrade complete`).

**Eltávolítás.** A `helm uninstall webapp -n gzbj1q` törli a release összes erőforrását: a Deploymenteket (és velük a ReplicaSeteket, Podokat), a Service-eket, a HPA-t és a két ConfigMapet. A **namespace megmarad** (`Active`), mert nem a chart hozta létre, hanem a `--create-namespace` kapcsoló, így a Helm release-éhez nem tartozik. A `kube-root-ca.crt` ConfigMap a Kubernetes sajátja, minden namespace-ben ott van. Az eltávolítás után ugyanaz a `./deploy.sh` újra telepíti az alkalmazást (`evidence/12-helm-uninstall.txt`, `evidence/12-helm-reinstall.txt`).

![Helm eltávolítás](docs/11-helm-uninstall.png)

## 10. Tesztelési eredmények

A kimenetek az `evidence/` könyvtárban találhatók.

| # | Teszt | Eredmény | Bizonyíték |
|---|---|---|---|
| 1 | Frontend elérése | Az Nginx visszaadja a HTML oldalt | `01-functional.txt`, 1. kép |
| 2 | `/api/message` | JSON válasz | `01-functional.txt`, 2. kép |
| 3 | `/api/info` ismételten | 10 hívásban 5 különböző hostname | `10-helm-verify.txt`, 3. kép |
| 4 | `/api/compute` | `execution_time: 5.0`, `result: 65124` | `01-functional.txt`, 4. kép |
| 5 | Backend replikák | Legalább 2 Python Pod fut | `02-low-load.txt` |
| 6 | Erőforrás-mérés | `kubectl top` mutatja a CPU/memória használatot | `04-high-load.txt` |
| 7 | Terhelés növelése | CPU: 365% a request arányában | `04-high-load.txt` |
| 8 | HPA megfigyelése | 2 → 5 replika | `04-high-load.txt` |
| 9 | Terhelés csökkentése | Vissza 2 replikára, `cpu: 1%` | `05-scale-down.txt` |
| 10 | Python Pod törlése | Új Pod jött létre, a szolgáltatás elérhető maradt | `06-python-recovery.txt` |
| 11 | Nginx Pod törlése | Új Pod jött létre, a frontend újra elérhető | `06-nginx-recovery.txt` |
| 12 | ConfigMap módosítása | Az új konfiguráció a restart után lép érvénybe | `07-nginx-config-update.txt`, `11-helm-upgrade.txt` |
| 13 | Python image frissítése | Rolling update 1.0 → 2.0, kiesés nélkül | `08-python-rolling-update.txt` |
| 14 | Telepítés Helmmel | Minden erőforrás települt | `12-helm-reinstall.txt`, `10-helm-verify.txt` |
| 15 | Frissítés Helmmel | A konfiguráció változás megjelent a futó alkalmazásban | `11-helm-upgrade.txt` |
| 16 | Eltávolítás Helmmel | A release és erőforrásai eltűntek, a namespace maradt | `12-helm-uninstall.txt` |

![Az Nginx frontend](docs/Képernyőkép%202026-12-15%20170007.png)

![Sikeres kommunikáció a Python backenddel (/api/message)](docs/Képernyőkép%202026-12-15%20185749.png)

![Két vagy több különböző backend hostname](docs/Képernyőkép%202026-12-15%20185803.png)

![CPU-igényes számítás (/api/compute)](docs/Képernyőkép%202026-12-15%20190022.png)
