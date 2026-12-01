FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libqrencode4 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /app/var && chown -R 10001:10001 /app
WORKDIR /app
COPY app.py .
COPY qrdo ./qrdo
COPY db ./db
COPY static ./static
USER 10001:10001
ENV HOST=0.0.0.0 PORT=8080 QRDOBR_DB=/app/var/demo.sqlite3
EXPOSE 8080
CMD ["python","app.py"]
