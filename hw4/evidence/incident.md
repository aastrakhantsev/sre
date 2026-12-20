# Ход инцидента — живой прогон по шагам

Последовательность действий для имитации инцидента, время потом рассчитаем по логам

---

## 1

Сначала просто как пользователь делаем заказа на http://localhost:8080.

`01.png` — каталог + успешный заказ

![Каталог и успешный заказ](screenshots/01.png)

Проверка:
```
curl -s localhost:8081/metrics | grep checkout_orders_total
```

```
# HELP backend_checkout_orders_total Исходы оформления заказа (POST /api/orders) по причине оплаты.
# TYPE backend_checkout_orders_total counter
backend_checkout_orders_total{result="paid"} 1
```

Все ок, `paid` вырос — у меня `paid` = 1

---

## 2 - ломаем БД payment

Включаю chaos:
```
curl -s -X POST localhost:8083/admin/chaos -H 'Content-Type: application/json' \
  -d '{"fail_rate":1.0,"stage":"db","fail_kind":"db_unavailable","latency_ms":0}'
```

Получаем:

`{"fail_rate":1,"latency_ms":0,"stage":"db","fail_kind":"db_unavailable"}`

---

## 3 Сбой глазами покупателя

Снова покупаю тот же товар на http://localhost:8080. Вижу, что заказ падает: «оплата не прошла» (402).

Скриншот: `02.png`

![Сбой оплаты на сайте](screenshots/02.png)

Проверка по метрике:
```
curl -s localhost:8081/metrics | grep checkout_orders_total
```
```
# HELP backend_checkout_orders_total Исходы оформления заказа (POST /api/orders) по причине оплаты.
# TYPE backend_checkout_orders_total counter
backend_checkout_orders_total{result="db_unavailable"} 1
backend_checkout_orders_total{result="paid"} 1
```

Да, `db_unavailable` растёт, а `paid` стоит на месте

---

## 4 нагрузка

Запускаю скрипт нагрузки (логин + покупки в цикле, чтобы алерты точно сработали):
```
./load/load.sh http://localhost:8080 0.2
```

Поток HTTP-ответов в терминале:
```
req #1 -> HTTP 402
req #2 -> HTTP 402
req #3 -> HTTP 402
req #4 -> HTTP 402
req #5 -> HTTP 402
req #6 -> HTTP 402
req #7 -> HTTP 402
req #8 -> HTTP 402
req #9 -> HTTP 402
req #10 -> HTTP 402
req #11 -> HTTP 402
...
```

Оставляю работать, пока не сработают алерты (шаг 5)

---

## 5 обнаружение — алерты

Смотрю алерты (vmalert UI или по API):
```
curl -s localhost:8880/api/v1/alerts | python3 -c 'import sys,json;d=json.load(sys.stdin);[print(a["labels"].get("alertname"),"|",a.get("state"),"|",a["labels"].get("severity")) for a in d["data"]["alerts"]]'
```

Скриншот: `03.png`

![Горящие алерты](screenshots/03.png)

При такой нагрзке:

`04.png`

![Поток HTTP 402](screenshots/04.png)

Горят алерты:
- CheckoutPaymentsFailing (critical)
- CheckoutDBUnavailable (critical)
- CheckoutZeroPurchases (critical)
- CircuitBreakerOpen (warning)
- Watchdog (none, всегда горит)

Grafana Explore с графиком `db_unavailable`:

`05.png`

![График db_unavailable растёт](screenshots/05.png)

---

## Шаг 6. Расследование — метрика → лог → трейс

1. **Метрика** `backend_checkout_orders_total{result="db_unavailable"}` растёт, `paid` стоит.
2. **Лог** backend: `reason="db_unavailable"`, `error="payment error 500: db_unavailable"`.
3. **Трейс** по trace_id `ebe292b4...`: `bank.authorize` — ок, `payments.persist` — ошибка (падает запись в БД payment).

Лог (VictoriaLogs):
`06.png`

![Лог с reason=db_unavailable и trace_id](screenshots/06.png)

Трейс (Tempo, trace_id=ebe292b481e054121effefb7221da179):
`07.png`

![Трейс: payments.persist падает](screenshots/07.png)

Root cause: `БД payment недоступна → payments.persist падает → payment возвращает 500 с reason=db_unavailable → backend пишет метрику db_unavailable и отдаёт покупателю 402. Банк (bank.authorize) и карты ни при чём.`


---

## Шаг 7. Mitigation — возвращаю БД в норму

Сбрасываю chaos:
```
curl -s -X POST localhost:8083/admin/chaos -H 'Content-Type: application/json' \
  -d '{"fail_rate":0.0,"stage":"db","fail_kind":"db_unavailable","latency_ms":0}'
```

Получили
```
{"fail_rate":0,"latency_ms":0,"stage":"db","fail_kind":"db_unavailable"}
```

Если склад товара ушёл в 0, пополняю (ресток, как админ):
```
curl -s -X POST localhost:8081/admin/products/3/restock -H 'Content-Type: application/json' \
  -H 'X-User-Name: admin' -H 'X-Session-Token: <admin-токен>' -d '{"qty":100}'
```
Ресток не понадобился — склад товара в наличии.

---

## Шаг 8. Восстановление — снова успешная покупка

Покупаю товар на сайте ещё раз - сейчас проходит

Проверка по метрике:
```
curl -s localhost:8081/metrics | grep checkout_orders_total
```

```
# HELP backend_checkout_orders_total Исходы оформления заказа (POST /api/orders) по причине оплаты.
# TYPE backend_checkout_orders_total counter
backend_checkout_orders_total{result="db_unavailable"} 45
backend_checkout_orders_total{result="paid"} 2
backend_checkout_orders_total{result="payment_service_unavailable"} 291
```
Да вот он наш paid увеличился на 1

---

## Шаг 9. Resolved — алерты ушли

Смотрю алерты ещё раз (та же команда из шага 5): все checkout-алерты должны быть inactive.

`08.png` — алерты не активны

![Алерты resolved](screenshots/08.png)

---
