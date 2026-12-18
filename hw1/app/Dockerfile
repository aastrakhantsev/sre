ARG VERSION=v1
FROM python:3.12-slim
WORKDIR /app
COPY main.py /app/
ARG VERSION=v1
ENV VERSION=$VERSION
EXPOSE 8080
CMD ["python", "main.py"]