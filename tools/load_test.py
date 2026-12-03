# Нагрузка на локальную копию: как на сервере — один процесс uvicorn, SQLite. Сценарий жителя:
# лента идей → список голосований → голосование → проголосовать → отменить голос (чтобы повторять круг).
# Запуск из корня репозитория: python tools/load_test.py → tools/load_result.json (около 2,5 минуты)
import asyncio
import json
import os
import statistics
import subprocess
import sys
import shutil
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "tools" / ".run"  # временная база, каждый запуск с нуля
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)
URL = "http://127.0.0.1:8034"
DB = BASE / "load.db"
DURATION = 60
env = dict(os.environ, DATABASE_URL="sqlite:///" + DB.as_posix(), ADMIN_PHONES="+79990000000", STAFF_CODE="",
           DEMO_DATA="true", DEBUG="true", PYTHONDONTWRITEBYTECODE="1")
backend = REPO / "backend"
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8034", "--log-level", "warning"],
                       cwd=backend, env=env)


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * p))] if values else None


async def prepare(n):
    async with httpx.AsyncClient(base_url=URL, timeout=30) as c:
        for _ in range(60):
            try:
                if (await c.get("/api/districts")).status_code == 200:
                    break
            except httpx.HTTPError:
                await asyncio.sleep(0.5)
        surveys = (await c.get("/api/surveys")).json()
        s = next(x for x in surveys if x["status"] == "active" and x["scope"] == "district")
        tokens = []
        for i in range(n):
            phone = f"+7914100{i:04d}"
            await c.post("/api/auth/request-code", json={"phone": phone})
            r = await c.post("/api/auth/verify-code", json={"phone": phone, "code": "1234", "district_id": s["district_id"], "adult": True, "consent": True})
            tokens.append(r.json()["access_token"])
        return s, tokens


async def run(users, s, tokens):
    lat, errors, codes = [], 0, {}
    rounds = 0
    stop = time.perf_counter() + DURATION
    limits = httpx.Limits(max_connections=users, max_keepalive_connections=users)

    async with httpx.AsyncClient(base_url=URL, timeout=30, limits=limits) as c:
        async def req(method, path, **kw):
            nonlocal errors
            t = time.perf_counter()
            try:
                r = await c.request(method, path, **kw)
                codes[r.status_code] = codes.get(r.status_code, 0) + 1
                if r.status_code >= 400:
                    errors += 1
            except httpx.HTTPError:
                errors += 1
                codes["timeout/conn"] = codes.get("timeout/conn", 0) + 1
            lat.append((time.perf_counter() - t) * 1000)

        async def resident(token):
            nonlocal rounds
            h = {"Authorization": "Bearer " + token}
            while time.perf_counter() < stop:
                await req("GET", "/api/ideas", headers=h)
                await req("GET", "/api/surveys", headers=h)
                await req("GET", f"/api/surveys/{s['id']}", headers=h)
                await req("POST", "/api/vote", json={"survey_id": s["id"], "option_id": s["options"][0]["id"]}, headers=h)
                await req("DELETE", f"/api/vote/{s['id']}", headers=h)
                rounds += 1

        t0 = time.perf_counter()
        await asyncio.gather(*(resident(tokens[i]) for i in range(users)))
        took = time.perf_counter() - t0
    return {"users": users, "seconds": round(took), "requests": len(lat), "rps": round(len(lat) / took, 1), "rounds": rounds,
            "errors": errors, "codes": {str(k): v for k, v in sorted(codes.items(), key=str)},
            "p50_ms": round(pct(lat, 0.50)), "p95_ms": round(pct(lat, 0.95)), "p99_ms": round(pct(lat, 0.99)),
            "mean_ms": round(statistics.mean(lat))}


async def main():
    s, tokens = await prepare(100)
    out = []
    for users in (50, 100):
        out.append(await run(users, s, tokens))
        print(json.dumps(out[-1], ensure_ascii=False), flush=True)
    async with httpx.AsyncClient(base_url=URL) as c:
        res = (await c.get("/api/results", params={"survey_id": s["id"]})).json()
    return out, res["total"]


try:
    result, total = asyncio.run(main())
finally:
    srv.terminate()
    srv.wait(10)
(REPO / "tools" / "load_result.json").write_text(json.dumps({"runs": result, "votes_total_after": total}, ensure_ascii=False, indent=1), encoding="utf-8")
print("votes_total_after", total)
