# Кастомный образ Grafana с корпоративным CA.
# Без этого установка VictoriaMetrics-плагинов падает на TLS-перехвате
# корпоративного прокси (certificate signed by unknown authority).
FROM grafana/grafana:latest
COPY corp-ca.crt /etc/ssl/certs/corp-ca.pem
USER root
RUN chmod 644 /etc/ssl/certs/corp-ca.pem && cat /etc/ssl/certs/corp-ca.pem >> /etc/ssl/certs/ca-certificates.crt
USER grafana
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
ENV SSL_CERT_DIR=/etc/ssl/certs