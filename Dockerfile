FROM node:24-slim AS web
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
COPY src/thesislock/messages.json /build/src/thesislock/messages.json
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY --from=web /build/src/thesislock/static ./src/thesislock/static
RUN pip install --no-cache-dir . && useradd --create-home --uid 10001 thesis \
    && mkdir /data && chown thesis /data
USER thesis
ENV THESISLOCK_HOME=/data
VOLUME /data
EXPOSE 8765
HEALTHCHECK CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8765/api/state', timeout=3)"]
# There is no login. Publish the port on this machine only: docker run -p 127.0.0.1:8765:8765 thesislock
ENTRYPOINT ["thesislock"]
CMD ["serve", "--host", "0.0.0.0"]
