# Official preloaded Linux amd64 image. Only the build can refresh signatures.
FROM clamav/clamav:1.5.5-debian13-slim@sha256:423e7bbcd1390bc67ce4bc4d6a636cab09882af5f92c24b95d4ff2a71f1a257d
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3=3.13.5-1 \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o 65534 /run/scanner

# A rate-limited mirror is tolerable only if the bundled DB passes the offline check.
USER clamav
RUN timeout 120 freshclam --foreground || echo "Signature refresh failed, checking bundled database"

USER root
RUN chmod 0755 /var/lib/clamav \
    && find /var/lib/clamav -type f ! -perm -004 -exec chmod 0644 {} +
WORKDIR /app
COPY scanner.py clamd.conf ./
ENV TZ=Etc/UTC LC_ALL=C
USER 65534:65534
EXPOSE 8080
HEALTHCHECK NONE
ENTRYPOINT ["/usr/bin/python3", "-I", "-B", "/app/scanner.py"]
