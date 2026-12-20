FROM golang:1.25-alpine AS build
WORKDIR /src
COPY . .
# Доверяем корпоративному CA, чтобы go mod tidy мог скачать модули
# (в корпоративной сети внешние TLS-сертификаты перехватываются прокси).
# update-ca-certificates уже входит в golang:alpine, сеть не нужна.
RUN cp corp-ca.crt /usr/local/share/ca-certificates/corp-ca.crt && \
    update-ca-certificates
RUN go mod tidy && CGO_ENABLED=0 GOOS=linux go build -o /out/app .

FROM alpine:3.20
COPY --from=build /out/app /usr/local/bin/app
EXPOSE 8083
ENTRYPOINT ["/usr/local/bin/app"]
