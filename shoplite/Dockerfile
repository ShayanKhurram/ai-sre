# One Dockerfile for every ShopLite service. Build from the shoplite/ directory:
#   docker build --target release --build-arg SERVICE=orders --build-arg VERSION=1.0.0 .
# `--target faulty` builds a variant with a defect, used by incident drills. The
# defective code is copied only into that target, so release images do not contain it.
FROM python:3.12-slim AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --require-hashes --no-deps -r requirements.txt

FROM deps AS base
ARG SERVICE
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY __init__.py shoplite/__init__.py
COPY common/ shoplite/common/
COPY ${SERVICE}/ shoplite/${SERVICE}/

FROM base AS faulty
ARG SERVICE
ARG VERSION=dev
COPY faulty/${SERVICE}/ shoplite/${SERVICE}/
ENV APP_VERSION=${VERSION} APP_MODULE=shoplite.${SERVICE}.main:app
USER 10001
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn \"$APP_MODULE\" --host 0.0.0.0 --port 8000"]

FROM base AS release
ARG SERVICE
ARG VERSION=dev
ENV APP_VERSION=${VERSION} APP_MODULE=shoplite.${SERVICE}.main:app
USER 10001
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn \"$APP_MODULE\" --host 0.0.0.0 --port 8000"]
