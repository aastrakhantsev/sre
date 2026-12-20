# Домашняя работа 4 — Управление инцидентами

Отчёт по инциденту checkout. Решение на основе стенда из hw3 (sre-observability-lab),
всё разворачивается и проверяется локально. Постмортем — в `postmortem/2026-12-20-checkout-db-unavailable.md`.
Скрины по шагам — в `evidence/screenshots/`.

## Сценарий

**Что ломаем:** БД payment становится недоступна. Это технический сбой инфраструктуры,
отличается от уже разобранных в hw3 кейсов (там были issuer_timeout — банк не ответил,
и card_declined — карта отклонена). Здесь проблема в слое хранения.

**Как инъецируем:** через админ-панель payment задаём chaos:

```
curl -s -X POST localhost:8083/admin/chaos -H 'Content-Type: application/json' \
  -d '{"fail_rate":1.0,"stage":"db","fail_kind":"db_unavailable","latency_ms":0}'
```

stage=db ломает шаг payments.persist (запись результата платежа в БД), fail_kind — причина.

**Радиус воздействия:** только оформление заказа (POST /api/orders). Логин, каталог товаров,
отзывы, склад — не затрагиваются. Внутри checkout ломается только оплата: заказ не проходит,
покупатель получает 402 «оплата не прошла».

**Стоп-критерии:** остановить эксперимент, если (а) метрика db_unavailable растёт без нашего
контроля, (б) алерт не срабатывает в течение 3 минут, (в) влияние вышло за пределы checkout.

**Безопасный возврат в норму:**

```
curl -s -X POST localhost:8083/admin/chaos -H 'Content-Type: application/json' \
  -d '{"fail_rate":0.0,"stage":"db","fail_kind":"db_unavailable","latency_ms":0}'
```

После этого БД payment «восстанавливается», и один успешный checkout подтверждает норму.

## Timeline (UTC)

| Время | Событие | Сигнал | Влияние на пользователя |
|---|---|---|---|
| 19:12:00 | Инъекция: БД payment недоступна | первый сбой checkout, reason=db_unavailable | заказы начинают падать |
| 19:12:29 | Алерты firing: CheckoutZeroPurchases, CheckoutDBUnavailable, затем CheckoutPaymentsFailing (19:13) | page (critical) | — |
| 19:21:15 | Mitigation: БД возвращена в норму (chaos сброшен) | — | покупки снова проходят |
| 19:22:04 | Алерты resolved | — | — |
| 19:51:00 | Первый успешный checkout (paid) после восстановления | метрика | восстановлено |

> Примечание про восстановление: по алертам сервис вернулся в норму в 19:22 (chaos сброшен,
> алерты resolved). Подтверждающая покупка (paid) была сделана в 19:51 — это задержка из-за
> ручного расследования и зависаний UI, а не из-за инцидента.

## Метрики времени

- **MTTD** (инъекция → обнаружение): 19:12:29 − 19:12:00 = **29 сек**
- **Время реакции** (обнаружение → mitigation): 19:21:15 − 19:12:29 = **8 мин 46 сек**
- **MTTR** (инъекция → восстановление): 19:22:04 − 19:12:00 = **10 мин 04 сек**

Ограничения: это локальный контролируемый эксперимент, «восстановление» — одна команда
(сброс chaos). Цифры «реакции» и MTTR частично раздуты ручной вознёй с UI между обнаружением
и mitigation — в реальном инциденте дежурный, получив page, сбросил бы БД быстрее. Метрики —
оценки, а не гарантия.

## Как проходил инцидент (по шагам)

Дословный ход из `evidence/incident.md`.

**1. Норма.** Сначала просто как пользователь делаем заказ на http://localhost:8080 — проходит. Метрика: `paid` = 1, других серий нет (стенд свежий).

![Каталог и успешный заказ](evidence/screenshots/01.png)

**2. Инъекция (ломаем БД payment).** Включаю chaos:
```
curl -s -X POST localhost:8083/admin/chaos -H 'Content-Type: application/json' \
  -d '{"fail_rate":1.0,"stage":"db","fail_kind":"db_unavailable","latency_ms":0}'
```
Получаем `{"fail_rate":1,"latency_ms":0,"stage":"db","fail_kind":"db_unavailable"}`.

**3. Сбой глазами покупателя.** Снова покупаю тот же товар на http://localhost:8080. Вижу, что заказ падает: «оплата не прошла» (402). Метрика: `db_unavailable` = 1, `paid` стоит на 1.

![Сбой оплаты на сайте](evidence/screenshots/02.png)

**4. Нагрузка.** Запускаю скрипт нагрузки (логин + покупки в цикле, чтобы алерты точно сработали):
```
./load/load.sh http://localhost:8080 0.2
```
В терминале идёт поток `req #N -> HTTP 402` — каждая покупка падает. Оставляю работать, пока не сработают алерты.

![Поток HTTP 402 из терминала](evidence/screenshots/04.png)

**5. Обнаружение — алерты.** Смотрю алерты по API:
```
curl -s localhost:8880/api/v1/alerts | python3 -c 'import sys,json;d=json.load(sys.stdin);[print(a["labels"].get("alertname"),"|",a.get("state"),"|",a["labels"].get("severity")) for a in d["data"]["alerts"]]'
```
Горят алерты: CheckoutPaymentsFailing (critical), CheckoutDBUnavailable (critical), CheckoutZeroPurchases (critical), CircuitBreakerOpen (warning), Watchdog (none, всегда горит).

![Горящие алерты](evidence/screenshots/03.png)

В Grafana Explore видно график `db_unavailable` — растёт, а `paid` стоит:

![График db_unavailable растёт](evidence/screenshots/05.png)

**6. Расследование — метрика → лог → трейс.**

1. Метрика `backend_checkout_orders_total{result="db_unavailable"}` растёт, `paid` стоит.
2. Лог backend (VictoriaLogs): `reason="db_unavailable"`, `error="payment error 500: db_unavailable"`.
3. Трейс по trace_id `ebe292b4...` (Tempo): `bank.authorize` — ок, `payments.persist` — ошибка (падает запись в БД payment).

Лог (VictoriaLogs):

![Лог с reason=db_unavailable и trace_id](evidence/screenshots/06.png)

Трейс (Tempo, trace_id=ebe292b481e054121effefb7221da179):

![Трейс: payments.persist падает](evidence/screenshots/07.png)

**Root cause:** БД payment недоступна → payments.persist падает → payment возвращает 500 с reason=db_unavailable → backend пишет метрику db_unavailable и отдаёт покупателю 402. Банк (bank.authorize) и карты ни при чём.

**7. Mitigation — возвращаю БД в норму.** Сбрасываю chaos:
```
curl -s -X POST localhost:8083/admin/chaos -H 'Content-Type: application/json' \
  -d '{"fail_rate":0.0,"stage":"db","fail_kind":"db_unavailable","latency_ms":0}'
```
Получили `{"fail_rate":0,"latency_ms":0,"stage":"db","fail_kind":"db_unavailable"}`. Ресток не понадобился — склад товара в наличии.

**8. Восстановление — снова успешная покупка.** Покупаю товар на сайте ещё раз — сейчас проходит. Метрика: `paid` увеличился на 1 (1 → 2).

**9. Resolved — алерты ушли.** Смотрю алерты ещё раз (та же команда из шага 5) — все checkout-алерты inactive, только Watchdog горит.

![Алерты resolved](evidence/screenshots/08.png)

## Разбор причин (без поиска виноватых)

- **Непосредственная причина:** БД payment недоступна → payments.persist падает → payment
  возвращает 500 с reason=db_unavailable → клиент получает 402.
- **Способствующие условия:** сценарий специально ломает БД; у payment нет фолбэка на случай
  недоступности хранилища; после открытия circuit breaker все запросы падают на разомкнутой
  цепи и маскируют исходную причину в общем алерте.
- **Что помогло:** бизнес-метрика с result, типизированная ошибка PaymentError (причина не
  теряется), связка метрика → лог → трейс, критичные алерты сработали.
- **Что помешало:** общий алерт CheckoutPaymentsFailing не говорил сразу, что это БД; шум
  от CircuitBreakerOpen.

## Action items

| Action item | Ответственный | Срок | Измеримый результат |
|---|---|---|---|
| Отдельный алерт CheckoutDBUnavailable на db_unavailable | SRE | 2026-12-27 | root cause виден по page, MTTR ниже — **реализовано и проверено в этом PR** |
| Фолбэк payment на случай недоступности БД (след.) | платежная команда | 2027-01-10 | успешные checkout не падают до нуля при падении БД |
| Меньше шума: не плодить алерты на каждую серию при открытом breaker (след.) | SRE | 2027-01-15 | меньше дублей в канале при сбое |

## Реализованное улучшение (в этом PR)

Добавил в `vmalert/alerts.yml` правило `CheckoutDBUnavailable`:

```
- alert: CheckoutDBUnavailable
  expr: increase(backend_checkout_orders_total{result="db_unavailable"}[2m]) > 0
  for: 0s
  labels: {severity: critical, service: backend, dependency: payment}
```

Смысл: раньше дежурный получал только общий CheckoutPaymentsFailing и должен был лезть в
метрику/лог, чтобы понять, что упала БД. Теперь по page сразу видно конкретную причину —
это сокращает время диагностики (влияет на MTTR).

Проверка эффекта (повторная инъекция db_unavailable): алерт CheckoutDBUnavailable сработал
(firing critical), а сброс chaos вернул всё в норму.

## Улики

В `evidence/screenshots/` — скрины по шагам (встроены в раздел «Как проходил инцидент»):
`01.png` (норма), `02.png` (сбой), `03.png`+`05.png` (алерты/метрика), `04.png` (нагрузка),
`06.png` (лог), `07.png` (трейс), `08.png` (resolved).

В `evidence/`:
- `incident.md` — пошаговый ход инцидента
- `incident-db-unavailable.txt` — timeline, метрики времени, метрика/лог/трейс

Постмортем: `postmortem/2026-12-20-checkout-db-unavailable.md`.