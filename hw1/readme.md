# Домашняя работа 1. Kubernetes: доступность сервиса

Записал скринкаст https://disk.360.yandex.ru/i/ZmMrHmgiNBYEcw

Таймкоды:
- 00:16 - создаем кластер
- 01:10 - собрался кластер
- 01:20 - первый сценарий - удаление pod
- 02:27 - второй сценарий - делаем not ready
- 05:03 - третий сценарий с обновлением
  
## Схема

Запрос идёт через Service. Service по label `app: web` выбирает Pods и держит их список в Endpoints. Наружу кластер смотрит через NodePort 30080. Внутри Pod отвечает на `/` (hello + версия + имя), `/live` и `/ready`

## Запуск с чистого кластера

```bash
kind create cluster --config kubernetes/kind-config.yaml --name hw1

docker build -t web:v1 --build-arg VERSION=v1 app/
docker build -t web:v2 --build-arg VERSION=v2 app/

kind load docker-image web:v1 web:v2 --name hw1

kubectl apply -f kubernetes/deployment.yaml
kubectl apply -f kubernetes/service.yaml

chmod +x load/load.sh load/analyze.sh
load/load.sh http://localhost:30080 30 evidence/scenario1.log
load/analyze.sh evidence/scenario1.log
```

`kind-config.yaml` в kubectl не подаю, это конфиг самого кластера. `load.sh` просто гоняет curl на NodePort и пишет построчно `timestamp|http_code|body`

## Версии

- Docker: 28.3.0 (демон 29.5.2 через colima)
- colima: v0.10.3 (limactl 2.3.1)
- kubectl: v1.38.0
- kind: v0.27.0
- ОС: macOS 27.2.1 (arm64)

## Сценарий 1. Удаление Pod

```bash
load/load.sh http://localhost:30080 30 evidence/s1.log &
kubectl delete pod web-<имя-пода> --wait=false
kubectl get pods -w
```

Замеры (`evidence/s1_summary.log`):

```
total=755 ok=754 errors=1 5xx=0
versions: 754 x v1
pods:     436 x web-6c8565c747-vj4xm, 247 x web-6c8565c747-82tvf (новый), 71 x web-6c8565c747-shfnw (удалённый)
```

В `kubectl get pods -w` видно, как удалённый Pod `shfnw` ушёл в Terminating, а ReplicaSet сразу поднял новый `82tvf`, который за пару секунд стал Running. Ready-реплик было 2, стало 1, вернулось к 2

Запросы шли через Service, поэтому при удалении они уходили на оставшийся Pod. Единственная ошибка — отказ соединения в момент, когда сервис ещё не выкинул Terminating Pod из Endpoints и запрос попал в уже закрывающийся контейнер. В целом почти незаметно, потому что второй Pod всё это время работал

## Сценарий 2. Отказ готовности

```bash
load/load.sh http://localhost:30080 30 evidence/s2.log &
POD=$(kubectl get pod -l app=web -o jsonpath='{.items[0].metadata.name}')
kubectl exec "$POD" -- python -c \
  'import urllib.request as u; r=u.Request("http://localhost:8080/unready",data=b"",method="POST"); print(u.urlopen(r).read().decode())'
```

wget в slim-образе нет, поэтому триггерю флаг через python. После `/unready` readiness probe ловит 503, под через пару секунд становится NotReady, и из Endpoints остаётся один адрес (`evidence/s2_endpoints.log`):

```
web    10.244.0.5:8080,10.244.0.7:8080   # до
web    10.244.0.5:8080                    # после
```

Замеры (`evidence/s2_summary.log`):

```
total=2222 ok=2222 errors=0 5xx=0
versions: 2222 x v1
restarts=0
```

Под не получает трафик и при этом не перезапущен — `restarts = 0` Важный момент: ready probe на `/ready` отдаёт 503, а liveness на `/live` — 200, поэтому Kubernetes просто убирает Pod из Endpoints, а не убивает его. Возврат через `/ready-on`, и под снова в строю

## Сценарий 3. Обновление v1 → v2

```bash
load/load.sh http://localhost:30080 60 evidence/s3.log &
kubectl set image deployment/web web=web:v2
kubectl rollout status deployment/web
```

Замеры (`evidence/s3_summary.log`):

```
total=1526 ok=1526 errors=0 5xx=0
versions: 258 x v1, 1268 x v2
pods:     665 x web-84dcf7f7d4-9ghmv (v2), 603 x web-84dcf7f7d4-xq454 (v2),
          154 x web-6c8565c747-46hf2 (v1), 104 x web-6c8565c747-pn7rn (v1)
```

Rollout идёт плавно из-за `maxUnavailable=0, maxSurge=1`: новый v2 поднимается и становится Ready, старый v1 выключается только после, так что простоя нет. В ответах видно, как v1 потихоньку уходит (258), а v2 растёт (1268). Ошибок 0, работает graceful shutdown — на SIGTERM приложение дожидается текущих запросов, плюс `terminationGracePeriodSeconds: 10`

## Границы гарантий

- **Отказ узла:** в kind узел один. Падает — теряются все Pods, Deployment поднимет новые только когда узел вернётся. На одном узле никакой гарантии по сути нет
- **Ошибка в обеих версиях:** если v1 и v2 ломаются одинаково (допустим, падает `/live`), liveness перезапускает Pods, но сервис всё равно недоступен. Старую рабочую версию Deployment сам не вернёт
- **Логическая ошибка, которую пробы не видят:** пробы смотрят только HTTP-ответ. Если приложение отвечает 200, но данные неверные, Kubernetes считает его здоровым и трафик идёт дальше. Пробы надо расширять под реальную логику
- **kubectl delete vs eviction:** `kubectl delete pod` удаляет сразу и узел не спрашивает. Eviction (перегрузка узла) идёт через узел, и вот от него уже защищает PDB
- **terminationGracePeriodSeconds и preStop:** дают время на аккуратное завершение — приложение получает SIGTERM, дорабатывает запросы и закрывается. Без этого запросы к умирающему Pod теряются
- **Стратегия:** maxUnavailable=0 значит, что рабочая реплика всегда есть, maxSurge=1 поднимает новую до остановки старой — обновление без простоев

## Доказательства

В `evidence/` лежат логи нагрузки по сценариям (`s1.log`, `s2.log`, `s3.log`), сводки (`s*_summary.log`), состояние Pods (`s1_pods.log`), Endpoints и restarts для сценария 2 (`s2_endpoints.log`, `s2_podstatus.log`) и версии инструментов (`00_env_and_manifests.log`)
