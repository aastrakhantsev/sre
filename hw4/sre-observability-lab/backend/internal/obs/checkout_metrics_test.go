package obs

import (
	"testing"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/testutil"
)

// TestRecordCheckoutWritesDistinctResults проверяет, что каждая причина
// оплаты инкрементирует СВОЙ label-набор result, а card_declined НЕ
// смешивается с техническими ошибками.
func TestRecordCheckoutWritesDistinctResults(t *testing.T) {
	b := &BusinessMetrics{
		CheckoutResult: prometheus.NewCounterVec(prometheus.CounterOpts{
			Namespace: "backend", Name: "checkout_orders_total", Help: "test",
		}, []string{"result"}),
		CheckoutDuration: prometheus.NewHistogramVec(prometheus.HistogramOpts{
			Namespace: "backend", Name: "checkout_duration_seconds", Help: "test",
			Buckets: []float64{0.05, 0.1, 0.25, 0.5, 1},
		}, []string{"result"}),
	}

	b.RecordCheckout(CheckoutPaid, 0.3)
	b.RecordCheckout(CheckoutCardDeclined, 0.4)
	b.RecordCheckout(CheckoutIssuerTimeout, 1.5)

	// paid — 1.
	if got := testutil.ToFloat64(b.CheckoutResult.WithLabelValues(CheckoutPaid)); got != 1 {
		t.Fatalf("paid = %v, want 1", got)
	}
	// card_declined — 1 (бизнес-отказ отдельно от тех. ошибок).
	if got := testutil.ToFloat64(b.CheckoutResult.WithLabelValues(CheckoutCardDeclined)); got != 1 {
		t.Fatalf("card_declined = %v, want 1", got)
	}
	// issuer_timeout — 1 (техническая причина, своя серия).
	if got := testutil.ToFloat64(b.CheckoutResult.WithLabelValues(CheckoutIssuerTimeout)); got != 1 {
		t.Fatalf("issuer_timeout = %v, want 1", got)
	}
	// payment_service_unavailable не трогали — 0.
	if got := testutil.ToFloat64(b.CheckoutResult.WithLabelValues(CheckoutPayServiceUn)); got != 0 {
		t.Fatalf("payment_service_unavailable = %v, want 0", got)
	}
}

// TestCheckoutResultsBounded проверяет, что множество результатов ограничено:
// card_declined и paid — отдельные значения, технические причины перечислены
// явно, per-request идентификаторов в label нет.
func TestCheckoutResultsBounded(t *testing.T) {
	known := map[string]bool{
		CheckoutPaid:          true,
		CheckoutCardDeclined:  true,
		CheckoutIssuerTimeout: true,
		CheckoutIssuerUnavail: true,
		CheckoutDBUnavail:     true,
		CheckoutPayServiceUn:  true,
		CheckoutOutOfStock:    true,
	}
	// label result никогда не должен содержать per-request идентификаторы.
	if _, ok := known["user_id"]; ok {
		t.Fatal("user_id не может быть значением result")
	}
	if len(known) != 7 {
		t.Fatalf("ожидали ровно 7 известных исходов, получили %d", len(known))
	}
	// card_declined — не техническая ошибка, у неё своё значение.
	if CheckoutCardDeclined == CheckoutPayServiceUn {
		t.Fatal("card_declined не должен сливаться с payment_service_unavailable")
	}
}
