FROM python:3.13-slim AS build
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip wheel --no-cache-dir --wheel-dir /wheels .
FROM python:3.13-slim
WORKDIR /app
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels techscout && rm -rf /wheels && useradd --system --uid 10001 techscout
COPY migrations migrations
COPY alembic.ini .
COPY seeds seeds
USER techscout
EXPOSE 8080
CMD ["python","-m","techscout"]
