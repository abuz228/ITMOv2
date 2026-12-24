# Практика 7.2. Классификация GitHub Issues и еженедельный отчёт

[Тестовый репозиторий с Issues](https://github.com/abuz228/lab_7-1_review/issues?q=is%3Aissue) · [Результаты классификации в GitHub](screenshots/labels.png)

## Три сценария n8n

1. [classify.json](workflows/classify.json) получает заголовок и описание, возвращает тип и уверенность модели.
2. [triage.json](workflows/triage.json) обрабатывает открытие Issue, вызывает классификатор и выбирает метку. При уверенности ниже 0,8 или неизвестном типе ставится `needs-triage` без автоматического комментария.
3. [weekly.json](workflows/weekly.json) по понедельникам в 09:00 (`0 9 * * MON`, часовой пояс сценария) собирает данные за предыдущую календарную неделю, группирует их, сохраняет результат и отправляет HTML-отчёт с разницей к прошлой неделе и AI-комментарием.

## Проверка на тестовых данных

| Случай | GitHub | Запуск в n8n |
|---|---|---|
| Ошибка | [#14](https://github.com/abuz228/lab_7-1_review/issues/14) | [Ветка bug после вызова классификатора](screenshots/01-bug-after-subworkflow.png) |
| Задача | [#15](https://github.com/abuz228/lab_7-1_review/issues/15) | [Ветка task](screenshots/task.png) |
| Новая возможность | [#16](https://github.com/abuz228/lab_7-1_review/issues/16) | [Ветка feature](screenshots/feature.png) |
| Неоднозначное описание | [#17](https://github.com/abuz228/lab_7-1_review/issues/17) | [Ветка needs-triage](screenshots/fallback-run.png) |

[Проверка низкой уверенности](screenshots/low-confidence.png) и [результат в Issue №13](screenshots/triage.png) демонстрируют поведение до переноса классификатора в отдельный сценарий.

## Еженедельная статистика

Запросы к GitHub за отчётный период: [созданные Issues](screenshots/02-github-issues-opened.png), [закрытые Issues](screenshots/03-github-issues-closed.png), [созданные PR](screenshots/04-github-prs-opened.png), [слитые PR](screenshots/05-github-prs-merged.png). Результаты группируются [по типам](screenshots/by-type.png) и [по авторам](screenshots/06-stats-by-author.png).

[Запуск Gmail](screenshots/07-successful-gmail-node.png) и [полученное письмо с Δ и AI-комментарием](screenshots/weekly-report.png). В экспортированной копии для PRs merged исправлен синтаксис фильтра `merged:`. Скриншоты отражают запуски до этой правки.

## Настройка после импорта

Импортировать классификатор первым. Указать свои подключения GitHub и LLM, выбрать импортированный классификатор в Execute Workflow и проверить входы title и body. Для другого репозитория обновить триггер, адреса установки меток и поисковые запросы. Подготовить метки bug, task, feature и needs-triage.

Создать Data Table `lab72_weekly_stats` с текстовыми столбцами `periodStart`, `periodEnd`, `statsJson`, выбрать её в обоих узлах таблицы. В Gmail выбрать собственное подключение и заменить `student@example.com` на адрес получателя. Для запуска по расписанию опубликовать недельный сценарий. Для проверки можно запустить его вручную.
