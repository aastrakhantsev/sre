# Runbook: сбой оплаты (checkout)

Короткая памятка дежурного по алертам на метрику
`backend_checkout_orders_total{result=...}`.

## Что это за метрика

`POST /api/orders` оформляет заказ и платит через payment-сервис. Каждый
исход оплаты пишется в `backend_checkout_orders_total` с label `result`:

| result | Тип | Что случилось |
|---|---|---|
| `paid` | успех | оплата прошла |
| `card_declined` | бизнес-отказ | банк отклонил карту (HTTP 200, не тех. сбой) |
| `issuer_timeout` | тех. сбой | банк не ответил вовремя |
| `issuer_unavailable` | тех. сбой | банк недоступен |
| `db_unavailable` | тех. сбой | БД payment недоступна |
| `payment_service_unavailable` | тех. сбой | payment недоступен / ретраи исчерпаны / breaker разомкнут |
| `out_of_stock` | бизнес (не оплата) | не хватает остатков, заказ 409 |

Есть и гистограмма `backend_checkout_duration_seconds{result=...}` — чтобы
отделить «медленно, но успешно» от «медленно падающих».

## Алерты и что делать

| Алерт | severity | Симптом | Что делать |
|---|---|---|---|
| `CheckoutPaymentsFailing` | critical (page) | доля тех. сбоев оплаты > 30% за 2м | смотреть трейс `checkout.process → payment.request → bank.authorize`, лог `checkout failed: payment service degraded` по `trace_id`; проверить status payment |
| `CheckoutZeroPurchases` | critical (page) | 2м подряд попытки есть, а `paid` нет | это «застрявший» checkout: смотреть backend/payment, трейсы, метрику по result |
| `CheckoutManyCardDeclines` | warning (ticket) | доля `card_declined` > 60% за 5м и >=3 штук | это бизнес-отказ, не page: проверить платёжный контракт, тестовый трафик, сломанный checkout |

## Порядок разбора технического сбоя (page)

1. Открой Grafana → Explore → VictoriaMetrics, запроси:
   ```
   sum by (result) (rate(backend_checkout_orders_total[5m]))
   ```
   Видно, какая именно причина растёт (`issuer_timeout`, `db_unavailable`...).
2. Возьми `request_id` из алерта/лога и посмотри:
   - трейс `checkout.process → payment.request → bank.authorize` (Tempo),
   - лог `checkout failed: payment service degraded` по `trace_id` (VictoriaLogs).
3. Если `issuer_timeout`/`issuer_unavailable` — проблема банка/внешняя, смотреть
   задержки и timeout. Если `db_unavailable` — БД payment, проверять Postgres.
   Если `payment_service_unavailable` без конкретной причины — чаще всего
   разомкнутый circuit breaker (см. метрику `backend_payment_circuit_breaker_state`,
   алерт `CircuitBreakerOpen`).

## Чего НЕ делать

- **Не открывать page на `card_declined`.** Это штатный ответ банка (HTTP 200),
  circuit breaker его НЕ считает отказом. Единичный отказ карты — норма.
- **Не считать `card_declined` технической ошибкой** — у него свой `result`,
  и он не должен будить дежурного (warning/ticket).
- **Не дергать circuit breaker вручную** по бизнес-отказам — это сломает
  оплату для всех покупателей из-за одной неверной карты.
- **Не путать «нет покупок» с «никто не покупает»**: алерт `CheckoutZeroPurchases`
  горит только когда попытки есть, а успехов нет. Тишину (нет трафика) он не палит.

## Безопасные шаги проверки

- Смотреть `/metrics` у backend (`curl localhost:8081/metrics | grep checkout`).
- Через админ-панель payment задавать chaos и возвращать обратно в `0`
  (`fail_rate=0`), проверяя, что `paid` снова растёт и алерты уходят в resolved.

## Эскалация

- critical (page) → немедленно: `CheckoutPaymentsFailing`, `CheckoutZeroPurchases`.
- warning (ticket) → в рабочее время: `CheckoutManyCardDeclines`.
- Ингибирование: если горит тех. сбой (`CheckoutPaymentsFailing`), бизнес-алерт
  `CheckoutManyCardDeclines` гасится, чтобы не спамить в один канал.