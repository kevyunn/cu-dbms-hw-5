# Домашняя работа 5. DocVault

DocVault на FastAPI хранит PDF в MinIO, извлекает текст после загрузки и выдаёт владельцу ссылку на документ сроком на час.

**Инфраструктура.** Бакет `docvault` доступен, все четыре диска работают.

![Проверка MinIO](results/screenshots/00-infrastructure.png)

**REST API.** Загруженный PDF появился в списке. Запрос без ключа вернул `401`.

![Загрузка PDF и проверка доступа](results/screenshots/01-rest-api.png)

**Метаданные.** У договора указаны владелец, тип файла и теги `original` и `private`.

![Метаданные и теги договора](results/screenshots/02-structure.png)

**Версии.** У договора три версии. После удаления маркера договор снова доступен.

![Восстановление договора](results/screenshots/03-versioning.png)

**Multipart.** Файл размером 50 МиБ загружен десятью частями.

![Размер файла и ETag](results/screenshots/04-multipart.png)

**Доступ.** Ссылка действует час. Анонимный запрос к оригиналу вернул `403`.

![Подписанная ссылка и проверка доступа](results/screenshots/05-access.png)

**Webhook.** После загрузки PDF воркер извлёк текст и сохранил его в TXT.

![Текст договора после конвертации](results/screenshots/07-events.png)

**Потеря диска.** Контрольные суммы файла до и после очистки `drive3` совпали.

![Сравнение MD5](results/screenshots/08-erasure.png)

**Аналитика.** MinIO из задания отклоняет `GROUP BY`. Итоги по группам рассчитаны отдельными запросами с `WHERE`.

![CSV и результаты запросов S3 Select](results/screenshots/09-select.png)

**Общая проверка.** `PASS=32 FAIL=2 SKIP=1`. Обе ошибки относятся к `GROUP BY`, проверки lifecycle прошли.

![Полный вывод проверки](results/screenshots/10-check-all.png)
