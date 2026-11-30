# Backend «Голос горожанина»

FastAPI backend для MVP платформы. Frontend в этот каталог не добавляется.

## Запуск

    cd backend
    py -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    uvicorn app.main:app --reload

Документация API доступна на http://127.0.0.1:8000/docs.

## Модерация

- GET /api/admin/moderation/queue показывает инициативы со статусом moderation.
- POST /api/admin/ideas/{id}/moderate принимает или отклоняет инициативу. Для отклонения обязателен reason; можно исправить topic.
- POST /api/admin/surveys запускает опрос и переводит инициативу в voting.
- POST /api/admin/surveys/{id}/close завершает активный опрос, фиксирует победивший вариант и переводит инициативу в in_progress.
- PATCH /api/admin/ideas/{id}/status переводит инициативу в in_progress или completed. Для завершения требуется фото результата.

- GET /api/admin/actions возвращает журнал действий модераторов (таблица moderation_actions).
