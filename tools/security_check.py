# Проверки безопасности на локальной копии: отдельная временная база с демо-данными, порт 8033.
# Запуск из корня репозитория: python tools/security_check.py → tools/sec_result.json
import concurrent.futures as cf
import json
import os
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
URL = "http://127.0.0.1:8033"
DB = BASE / "sec.db"

env = dict(os.environ, DATABASE_URL="sqlite:///" + DB.as_posix(), ADMIN_PHONES="+79990000000", STAFF_CODE="",
           DEMO_DATA="true", DEBUG="true", UPLOAD_DIR=(BASE / "sec_uploads").as_posix(), PYTHONDONTWRITEBYTECODE="1")
backend = REPO / "backend"
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8033", "--log-level", "warning"],
                       cwd=backend, env=env)
c = httpx.Client(base_url=URL, timeout=30)
for _ in range(60):
    try:
        if c.get("/api/districts").status_code == 200:
            break
    except httpx.HTTPError:
        time.sleep(0.5)

R = {}


def login(phone, district=None):
    c.post("/api/auth/request-code", json={"phone": phone})
    r = c.post("/api/auth/verify-code", json={"phone": phone, "code": "1234", "district_id": district, "adult": True, "consent": True})
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["access_token"]}


try:
    surveys = c.get("/api/surveys").json()
    s = next(x for x in surveys if x["status"] == "active" and x["scope"] == "district")
    district = s["district_id"]
    other = next(d["id"] for d in c.get("/api/districts").json() if d["id"] != district)
    me = login("+79140000101", district)

    # 1. 100 повторных голосов одного жителя: последовательно и одновременно
    codes = [c.post("/api/vote", json={"survey_id": s["id"], "option_id": s["options"][0]["id"]}, headers=me).status_code for _ in range(100)]
    me2 = login("+79140000102", district)
    with cf.ThreadPoolExecutor(50) as ex:
        par = list(ex.map(lambda _: httpx.post(URL + "/api/vote", json={"survey_id": s["id"], "option_id": s["options"][1]["id"]}, headers=me2, timeout=30).status_code, range(100)))
    res = c.get("/api/results", params={"survey_id": s["id"]}).json()
    R["vote_repeat"] = {"sequential_201": codes.count(201), "sequential_409": codes.count(409),
                        "parallel_201": par.count(201), "parallel_409": par.count(409), "parallel_other": len(par) - par.count(201) - par.count(409),
                        "total_votes_in_results": res["total"]}

    # 2. Голос в чужом округе
    stranger = login("+79140000103", other)
    R["vote_other_district"] = c.post("/api/vote", json={"survey_id": s["id"], "option_id": s["options"][0]["id"]}, headers=stranger).status_code

    # 3. Повторная поддержка идеи: 100 попыток
    ideas = c.get("/api/ideas", headers=me).json()
    sup = next((i for i in ideas if i["status"] == "support" and i["district_id"] == district and i["author_id"] != 0), None)
    if sup:
        sc = [c.post(f"/api/ideas/{sup['id']}/support", headers=me).status_code for _ in range(100)]
        after = c.get(f"/api/ideas/{sup['id']}", headers=me).json()["support_count"]
        R["support_repeat"] = {"ok": sc.count(200), "refused": len(sc) - sc.count(200), "count_before": sup["support_count"], "count_after": after}

    # 4. Действия модератора от имени жителя
    admin_calls = [("get", "/api/admin/ideas"), ("get", "/api/admin/users"), ("get", "/api/admin/comments"), ("get", "/api/admin/actions"),
                   ("post", "/api/admin/ideas/1/moderate", {"decision": "approve"}), ("patch", "/api/admin/ideas/1/status", {"status": "completed"}), ("patch", "/api/admin/comments/1", {"hidden": True}), ("post", "/api/admin/ideas/1/revision", {"reason": "тест"}),
                   ("post", "/api/admin/ideas/1/deletion", {"approve": True}), ("get", "/api/admin/surveys/1/ballots"),
                   ("post", "/api/admin/surveys", {"title": "Тест", "options": [{"text": "a"}, {"text": "b"}]}), ("post", "/api/admin/surveys/1/close", {})]
    statuses = []
    for call in admin_calls:
        r = getattr(c, call[0])(call[1], headers=me, **({"json": call[2]} if len(call) > 2 else {}))
        statuses.append(r.status_code)
    no_token = [getattr(c, call[0])(call[1], **({"json": call[2]} if len(call) > 2 else {})).status_code for call in admin_calls]
    R["admin_as_user"] = {"calls": len(admin_calls), "statuses": statuses, "allowed": sum(1 for x in statuses if x < 400),
                          "no_token_statuses": sorted(set(no_token))}
    role_change = c.patch("/api/admin/users/1/role", json={"role": "admin"}, headers=me).status_code
    R["self_promote"] = role_change

    # 5. Подделка токена: изменённая подпись и роль
    tok = me["Authorization"].split()[1]
    head, body, sig = tok.split(".")
    bad = [c.get("/api/auth/me", headers={"Authorization": "Bearer " + t}).status_code for t in
           (f"{head}.{body}.{sig[:-2]}AA", f"{head}.{body}.", "eyJhbGciOiJub25lIn0." + body + ".")]
    R["forged_token"] = bad

    # 6. Подбор кода: сколько неверных попыток до блокировки
    phone = "+79140000104"
    c.post("/api/auth/request-code", json={"phone": phone})
    tries = []
    for code in range(1000, 1020):
        tries.append(c.post("/api/auth/verify-code", json={"phone": phone, "code": str(code) if code != 1234 else "0000", "adult": True, "consent": True}).status_code)
    right_after_lock = c.post("/api/auth/verify-code", json={"phone": phone, "code": "1234", "adult": True, "consent": True}).status_code
    R["code_bruteforce"] = {"attempts": len(tries), "401_before_lock": tries.index(429) if 429 in tries else None,
                            "429": tries.count(429), "right_code_after_lock": right_after_lock}

    # 7. XSS: текст с HTML и скриптами сохраняется как текст
    payloads = ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '"><svg onload=alert(1)>', 'javascript:alert(1)', '<a href="javascript:alert(1)">x</a>']
    stored = 0
    idea_ids = []
    for i, p in enumerate(payloads):
        r = c.post("/api/ideas", json={"title": f"XSS {i} {p}"[:200], "description": f"Проверка {p} текст описания", "district_id": district, "topic": "other", "draft": True}, headers=me)
        if r.status_code == 201:
            stored += 1
            idea_ids.append(r.json()["id"])
    comm = [c.post(f"/api/surveys/{s['id']}/comments", json={"text": f"Комментарий {p}"}, headers=me).status_code for p in payloads]
    photo_js = c.post("/api/ideas", json={"title": "Фото", "description": "Ссылка на фото javascript", "district_id": district, "photo_url": "javascript:alert(1)"}, headers=me).status_code
    R["xss"] = {"payloads": len(payloads), "ideas_saved_as_text": stored, "comments": comm, "idea_ids": idea_ids, "javascript_photo_url": photo_js,
                "csp": c.get("/").headers.get("content-security-policy")}

    # 8. Загрузка не-картинок
    files = {
        "html под видом jpg": b"<html><script>alert(1)</script></html>",
        "php": b"<?php system($_GET['c']); ?>",
        "svg со скриптом": b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        "exe (MZ)": b"MZ\x90\x00" + b"\x00" * 100,
        "pdf": b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n",
        "пустой": b"",
        "6 МБ": b"\xff\xd8\xff" + b"\x00" * (6 * 1024 * 1024),
    }
    png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f00f0005fe02fe0dc4c6c70000000049454e44ae426082")
    up = {k: c.post("/api/uploads", content=v, headers={**me, "Content-Type": "application/octet-stream"}).status_code for k, v in files.items()}
    up["настоящий png"] = c.post("/api/uploads", content=png, headers={**me, "Content-Type": "image/png"}).status_code
    R["uploads"] = up
    R["uploads_without_login"] = c.post("/api/uploads", content=png).status_code

    # 9. Чужая идея: правка и удаление
    other_user = login("+79140000105", district)
    if idea_ids:
        R["foreign_idea"] = {"edit": c.put(f"/api/ideas/{idea_ids[0]}/edit", json={"title": "Чужая правка", "description": "Попытка изменить чужую идею", "district_id": district}, headers=other_user).status_code,
                             "delete": c.delete(f"/api/ideas/{idea_ids[0]}", headers=other_user).status_code,
                             "read_draft": c.get(f"/api/ideas/{idea_ids[0]}", headers=other_user).status_code}
finally:
    srv.terminate()
    srv.wait(10)

(REPO / "tools" / "sec_result.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(R, ensure_ascii=False, indent=1))
