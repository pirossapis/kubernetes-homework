#!/usr/bin/env python3
"""Kubernetes homework - Python alkalmazás.

Egyetlen Docker image, két működési mód (APP_MODE környezeti változó):
  * server          - Flask API (waitress WSGI szerverrel)
  * load-generator  - rendszeres terhelést generál a backend /api/compute végpontjára
"""
import logging
import math
import os
import signal
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor

APP_NAME = "Kubernetes homework"
VERSION = "2.0"

MAX_COMPUTE_SECONDS = 15.0      # a /api/compute felső időkorlátja
DEFAULT_COMPUTE_SECONDS = 1.0   # ha nincs ?seconds paraméter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("app")


# ---------------------------------------------------------------------------
# SERVER mód
# ---------------------------------------------------------------------------
def create_app():
    from flask import Flask, jsonify, request

    app = Flask(__name__)
    app.json.sort_keys = False  # a kulcsok a megadott sorrendben jelenjenek meg

    def hostname():
        # A hostname dinamikusan, a konténer környezetéből jön (Pod neve)
        return socket.gethostname()

    @app.get("/api/message")
    def message():
        return jsonify(message="Hello from Python v2!", application=APP_NAME)

    @app.get("/api/info")
    def info():
        return jsonify(hostname=hostname(), version=VERSION)

    @app.get("/api/compute")
    def compute():
        raw = request.args.get("seconds", str(DEFAULT_COMPUTE_SECONDS))
        try:
            seconds = float(raw)
        except ValueError:
            return jsonify(error="'seconds' must be a number"), 400
        if not math.isfinite(seconds) or seconds < 0:
            return jsonify(error="'seconds' must be a non-negative number"), 400
        seconds = min(seconds, MAX_COMPUTE_SECONDS)  # max. 15 mp

        start = time.perf_counter()
        primes_found = count_primes(seconds)
        elapsed = time.perf_counter() - start

        return jsonify(
            hostname=hostname(),
            execution_time=round(elapsed, 2),
            calculation="prime numbers",
            result=primes_found,
        )

    @app.get("/health")
    def health():
        return jsonify(status="ok"), 200

    return app


def is_prime(n):
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    limit = math.isqrt(n)
    for d in range(3, limit + 1, 2):
        if n % d == 0:
            return False
    return True


def count_primes(seconds):
    """Prímeket keres a megadott ideig (CPU-igényes munka). Visszaadja a talált prímek számát."""
    deadline = time.perf_counter() + seconds
    count = 0
    n = 2
    while time.perf_counter() < deadline:
        if is_prime(n):
            count += 1
        n += 1
    return count


def run_server():
    from waitress import serve

    port = int(os.environ.get("PORT", "5000"))
    log.info("Starting server mode on 0.0.0.0:%d (version %s, host %s)",
             port, VERSION, socket.gethostname())

    # PID 1-ként a Python nem kap alapértelmezett SIGTERM kezelést, ezért kell handler,
    # különben a Pod leállítása a terminationGracePeriodSeconds (30 mp) végéig tartana.
    def _terminate(signum, frame):
        log.info("SIGTERM received, shutting down")
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _terminate)
    serve(create_app(), host="0.0.0.0", port=port, threads=16, ident="python-backend")


# ---------------------------------------------------------------------------
# LOAD-GENERATOR mód
# ---------------------------------------------------------------------------
def env_required(name, cast):
    """A terhelésgenerátor minden paramétere környezeti változóból (ConfigMap) érkezik."""
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        log.error("Missing required environment variable: %s", name)
        sys.exit(2)
    try:
        return cast(value.strip())
    except ValueError:
        log.error("Invalid value for %s: %r", name, value)
        sys.exit(2)


def send_request(idx, url, duration, timeout):
    import requests

    started = time.perf_counter()
    try:
        resp = requests.get(f"{url}/api/compute", params={"seconds": duration}, timeout=timeout)
        took = time.perf_counter() - started
        if resp.status_code == 200:
            data = resp.json()
            log.info("request #%d OK    status=200 backend=%s execution_time=%s result=%s round_trip=%.2fs",
                     idx, data.get("hostname"), data.get("execution_time"), data.get("result"), took)
            return True
        log.warning("request #%d FAIL  status=%d round_trip=%.2fs", idx, resp.status_code, took)
        return False
    except Exception as exc:  # kapcsolati hibák, timeoutok, hibás JSON ...
        took = time.perf_counter() - started
        log.error("request #%d ERROR  %s: %s (after %.2fs)", idx, type(exc).__name__, exc, took)
        return False


def run_load_generator():
    backend_url = env_required("BACKEND_URL", str).rstrip("/")
    interval = env_required("REQUEST_INTERVAL", float)
    duration = env_required("COMPUTE_DURATION", float)
    concurrency = env_required("CONCURRENT_REQUESTS", int)

    if interval < 0 or duration < 0 or concurrency < 1:
        log.error("Invalid configuration: REQUEST_INTERVAL>=0, COMPUTE_DURATION>=0, CONCURRENT_REQUESTS>=1 required")
        sys.exit(2)

    timeout = min(duration, MAX_COMPUTE_SECONDS) + 15  # tartalék a sorban állásra/lassulásra
    log.info("Starting load-generator mode: BACKEND_URL=%s REQUEST_INTERVAL=%s COMPUTE_DURATION=%s "
             "CONCURRENT_REQUESTS=%s", backend_url, interval, duration, concurrency)

    def _terminate(signum, frame):
        log.info("SIGTERM received, stopping load generator")
        os._exit(0)  # a worker szálak ne tartsák vissza a kilépést

    signal.signal(signal.SIGTERM, _terminate)

    batch = 0
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        while True:  # végtelen ciklus: manuális beavatkozás nélkül fut
            batch += 1
            started = time.perf_counter()
            futures = [executor.submit(send_request, i + 1, backend_url, duration, timeout)
                       for i in range(concurrency)]
            ok = sum(1 for f in futures if f.result())
            log.info("batch #%d done: ok=%d failed=%d in %.2fs, sleeping %ss",
                     batch, ok, concurrency - ok, time.perf_counter() - started, interval)
            time.sleep(interval)


# ---------------------------------------------------------------------------
def main():
    mode = os.environ.get("APP_MODE", "server").strip().lower()
    if mode == "server":
        run_server()
    elif mode == "load-generator":
        run_load_generator()
    else:
        log.error("Unknown APP_MODE %r (expected 'server' or 'load-generator')", mode)
        sys.exit(2)


if __name__ == "__main__":
    main()
