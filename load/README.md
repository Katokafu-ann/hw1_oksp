# Нагрузочное тестирование

Для запуска требуется установленный k6 и работающий сервис.

## Переменные

- BASE_URL — адрес сервиса (по умолчанию http://localhost:8081).
- RATE — целевое количество итераций в секунду.
- DURATION — продолжительность теста.

## Смешанная нагрузка

Пример запуска на 32 RPS:

```bash
BASE_URL=http://localhost:8081 RATE=32 DURATION=30s k6 run --summary-export results/mixed_32rps.json load/load_test.js
```

## Проверка тяжёлой операции

Пример запуска:

```bash
BASE_URL=http://localhost:8081 RATE=1 DURATION=15s k6 run --summary-export results/summary_1rps.json load/summary_test.js
```

Сценарий проверяет GET /api/summary.
