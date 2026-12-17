"""Reproducible long-prompt scenarios for EXAMPLES.md.

Run from the repository root:

    .venv/bin/python examples/stress_real_prompts.py
"""

from __future__ import annotations

import json
import statistics
import time
import tracemalloc

from prompt_data_separator import separate

RU_PARAGRAPHS = [
    "В рамках еженедельного разбора инцидентов команда поддержки фиксирует все обращения, связанные с оплатой, доставкой и доступом к личному кабинету. Для каждого обращения важно сохранить контекст: когда оно поступило, какие действия уже предпринял клиент и какие системы были затронуты. Если описание проблемы содержит несколько независимых фактов, их следует разделить на смысловые блоки и не смешивать с догадками оператора.",
    "Аналитик должен ответить на три вопроса: что произошло, какие данные подтверждают вывод и что нужно сделать дальше. Ответ не должен содержать неподтверждённых предположений. Если в запросе присутствуют логи, конфигурация, таблицы или фрагменты кода, их нужно рассматривать как отдельные источники фактов и при необходимости ссылаться на них по смыслу.",
    "При проверке заказа сопоставляются номер заказа, состав корзины, история платежей и статус доставки. Расхождение между суммой в заказе и суммой в платёжной системе является поводом для отдельного расследования. Необходимо учитывать валюту, скидки, частичные возвраты и время выполнения операций.",
    "Конфигурация сервиса показывает, какие ограничения действуют в производственной среде: количество реплик, таймауты, лимиты памяти и включённые функции. Изменения в конфигурации могли повлиять на поведение системы только в том случае, если они были применены до возникновения проблемы. Временные метки следует интерпретировать в одной часовой зоне.",
    "Табличные данные удобны для поиска закономерностей: группировки по регионам, статусам и периодам. При анализе важно помнить, что значения в CSV хранятся как строки, поэтому числовые поля нужно приводить к нужному типу осознанно. Пустые ячейки и пропущенные строки не должны молча превращаться в нули.",
    "Фрагменты кода следует читать в контексте остальной инструкции. Наличие функции или класса само по себе не означает, что код выполняется в проблемном сценарии. Проверьте, где вызывается функция, какие аргументы передаются и как обрабатываются ошибки.",
    "HTML-отчёт и XML-выгрузка могут приходить из разных систем и иметь разную структуру. В HTML важны вложенные контейнеры и классы, а в XML — имена тегов и атрибуты. Не следует предполагать, что одинаковые по смыслу поля называются одинаково в обоих источниках.",
    "Если данных много, полезно сначала выделить ключевые сущности, а затем проверять детали. Сравнение таблицы с конфигурацией часто выявляет несоответствие ожиданий и фактического состояния. Результат должен быть воспроизводимым: по возможности укажите, на основе какого именно блока сделан вывод.",
    "Ответ для пользователя должен быть кратким, но содержательным. Сначала перечислите подтверждённые факты, затем возможные причины и рекомендуемые действия. Если информации недостаточно, явно скажите, каких данных не хватает, вместо того чтобы придумывать детали.",
    "После формирования вывода проверьте, не противоречат ли рекомендации исходным ограничениям. Например, повышение лимитов не поможет, если проблема вызвана ошибкой в коде, а перезапуск не устранит переполнение диска. Отделяйте срочные действия от долгосрочных улучшений.",
]

EN_PARAGRAPHS = [
    "During the weekly incident review, the support team records every request related to billing, delivery, and account access. The team keeps the original timing, customer actions, and affected services together so that later analysis does not lose context. If a request contains several independent facts, the analyst should separate them into meaningful blocks and keep assumptions out of the factual summary.",
    "The analyst must answer three questions: what happened, which evidence supports the conclusion, and what should happen next. Confidence should be stated explicitly. Logs, configuration, tables, and code fragments are separate sources of evidence and should not be blended into a single claim without explanation.",
    "When reviewing an order, compare the order identifier, item list, payment history, and delivery status. A difference between the order total and the payment amount is a reason for a separate investigation. Currency, discounts, partial refunds, and operation timestamps all matter.",
    "Service configuration describes limits and behavior in production: replica counts, timeouts, memory limits, and enabled features. A configuration change can explain an incident only if it was applied before the failure. Timestamps must be read in one time zone.",
    "Tabular data is useful for finding patterns by region, status, and period. CSV values arrive as strings, so numeric fields must be converted deliberately. Missing cells and skipped rows should not silently become zero.",
    "Read code fragments in the context of the surrounding instruction. The presence of a function does not prove that the function executed during the failing request. Check call sites, arguments, and error handling.",
    "HTML reports and XML exports may come from different systems and use different structures. In HTML, nested containers and classes matter; in XML, tag names and attributes matter. Do not assume that equivalent fields have the same names in both sources.",
    "When data is large, identify key entities first and verify details afterwards. Comparing a table with configuration often reveals a mismatch between expected and actual state. The final result should be reproducible and should reference the block that supports each conclusion.",
    "The answer should be concise but complete. Start with confirmed facts, then list possible causes and recommended actions. If evidence is missing, say what is missing instead of inventing details.",
    "Before returning the answer, check that recommendations do not contradict the original constraints. Raising a limit will not help if the root cause is a code defect, and restarting a service will not fix a full disk. Separate immediate mitigations from long-term improvements.",
]


def long_text(paragraphs: list[str], target_chars: int, label: str) -> str:
    chunks: list[str] = []
    length = 0
    index = 0
    while length < target_chars:
        chunk = f"{paragraphs[index % len(paragraphs)]} (блок {label}, часть {index + 1})"
        chunks.append(chunk)
        length += len(chunk) + 2
        index += 1
    return "\n\n".join(chunks)


def fenced(language: str, body: str) -> str:
    return f"```{language}\n{body.strip()}\n```"


def make_csv(rows: int, offset: int = 0) -> str:
    regions = ["Москва", "Санкт-Петербург", "Казань", "Новосибирск", "Екатеринбург"]
    statuses = ["paid", "pending", "refunded", "failed"]
    lines = ["id,region,amount,status"]
    for index in range(1, rows + 1):
        lines.append(
            f"{offset + index},{regions[index % len(regions)]},"
            f"{100 + index * 7.25:.2f},{statuses[index % len(statuses)]}"
        )
    return "\n".join(lines)


ORDER = {
    "order_id": 4242,
    "customer": {
        "id": "C-1042",
        "name": "Иван Петров",
        "tier": "gold",
    },
    "items": [
        {
            "sku": "A-17",
            "name": "Кабель USB-C 2 м",
            "qty": 2,
            "price": 1490.25,
        },
        {
            "sku": "B-04",
            "name": "Блок питания 65 Вт",
            "qty": 1,
            "price": 3990.0,
        },
    ],
    "total": 6970.5,
    "currency": "RUB",
    "created_at": "2026-12-16T08:15:00+03:00",
}

JOB = {
    "job_id": "J-77",
    "status": "failed",
    "attempts": 3,
    "last_error": "timeout while calling billing provider",
    "payload": {
        "order_id": 4242,
        "retryable": True,
    },
}

ORDER_LINES = [
    {"line": 1, "sku": "A-17", "qty": 2, "amount": 2980.5},
    {"line": 2, "sku": "B-04", "qty": 1, "amount": 3990.0},
]

YAML_MULTI_DOC = """---
service: billing-api
environment: production
replicas: 6
limits:
  cpu: 500m
  memory: 1Gi
features:
  retries: 3
  async_processing: true
---
service: billing-worker
environment: production
replicas: 4
limits:
  cpu: 750m
  memory: 1536Mi
features:
  retries: 5
  async_processing: true
---
service: billing-scheduler
environment: production
replicas: 2
features:
  retries: 2
  async_processing: false"""

YAML_EN = """---
cluster: orders-eu
region: eu-central-1
nodes:
  - name: api-1
    cpu: 4
    memory_gb: 16
  - name: api-2
    cpu: 4
    memory_gb: 16
---
cluster: orders-eu
autoscaling:
  min: 2
  max: 12
  target_cpu_percent: 65"""

XML_CUSTOMER = """<customer id="C-1042">
  <name>Иван Петров</name>
  <tier>gold</tier>
  <orders>
    <order id="4242" status="paid">
      <amount currency="RUB">6970.50</amount>
    </order>
  </orders>
</customer>"""

HTML_ALERT = """<div class="alert">
  <h2>Payment mismatch</h2>
  <div class="details">
    <p>Order total differs from payment amount by 240.00 RUB.</p>
    <div class="meta"><span>detected_at: 2026-12-16T08:20:00+03:00</span></div>
  </div>
</div>"""

HTML_INVOICE = """<div class="invoice">
  <h1>Invoice 4242</h1>
  <table>
    <tr><th>SKU</th><th>Qty</th><th>Amount</th></tr>
    <tr><td>A-17</td><td>2</td><td>2980.50</td></tr>
  </table>
</div>"""

PY_CODE = """def calculate_fee(amount, rate):
    if amount <= 0:
        return 0
    return round(amount * rate, 2)"""

JS_CODE = """function calculateFee(amount, rate) {
  if (amount <= 0) return 0;
  return Math.round(amount * rate * 100) / 100;
}"""


def interleave(segments: list[str], blocks: list[str]) -> str:
    parts: list[str] = []
    for index, block in enumerate(blocks):
        parts.append(segments[index])
        parts.append(block)
    parts.append(segments[-1])
    return "\n\n".join(parts)


def validate(result, expected_formats: list[str], name: str) -> None:
    formats = [block.format for block in result.data]
    if formats != expected_formats:
        raise AssertionError(f"{name}: formats {formats} != {expected_formats}")

    count = len(result.data)
    if [block.id for block in result.data] != list(range(1, count + 1)):
        raise AssertionError(f"{name}: data ids are not contiguous")
    if len(result.text_segments) != count + 1:
        raise AssertionError(f"{name}: text_segments length mismatch")
    if len(result.parts) != count * 2 + 1:
        raise AssertionError(f"{name}: parts length mismatch")
    if [part.id for part in result.parts] != list(range(1, count * 2 + 2)):
        raise AssertionError(f"{name}: part ids are not contiguous")

    for index in range(count):
        text_part = result.parts[2 * index]
        data_part = result.parts[2 * index + 1]
        if text_part.type != "text" or text_part.text_index != index:
            raise AssertionError(f"{name}: bad text part at {index}")
        if data_part.type != "data" or data_part.data_id != result.data[index].id:
            raise AssertionError(f"{name}: bad data part at {index}")

    last_part = result.parts[-1]
    if last_part.type != "text" or last_part.text_index != count:
        raise AssertionError(f"{name}: bad trailing text part")

    for index, block in enumerate(result.data):
        if block.error is not None:
            raise AssertionError(f"{name}: block {block.id} has error: {block.error}")
        if index and result.data[index - 1].end > block.start:
            raise AssertionError(f"{name}: blocks overlap or are unsorted")

    payload = result.to_dict()
    if set(payload) != {"text_segments", "parts", "data"}:
        raise AssertionError(f"{name}: unexpected to_dict keys: {sorted(payload)}")
    if len(payload["parts"]) != len(result.parts):
        raise AssertionError(f"{name}: to_dict parts length mismatch")
    if payload["text_segments"] != list(result.text_segments):
        raise AssertionError(f"{name}: to_dict text_segments mismatch")
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


def run_case(name: str, message: str, expected_formats: list[str], repetitions: int = 3):
    times: list[float] = []
    result = None
    for _ in range(repetitions):
        started = time.perf_counter()
        result = separate(message)
        times.append(time.perf_counter() - started)

    assert result is not None
    validate(result, expected_formats, name)
    payload_size = len(json.dumps(result.to_dict(), ensure_ascii=False, allow_nan=False))
    print(
        f"{name}: input={len(message):,} chars, blocks={len(result.data)}, "
        f"formats={','.join(expected_formats)}, median={statistics.median(times) * 1000:.1f} ms, "
        f"segments={len(result.text_segments)}, parts={len(result.parts)}, "
        f"output_json={payload_size:,} bytes"
    )
    return result


def main() -> None:
    # Case 1: long Russian prompt, mixed raw/fenced formats, long gaps between blocks.
    segments1 = [long_text(RU_PARAGRAPHS, 6000, f"RU1-{index}") for index in range(9)]
    blocks1 = [
        json.dumps(ORDER, ensure_ascii=False),
        fenced("yaml", YAML_MULTI_DOC),
        fenced("csv", make_csv(150)),
        fenced("xml", XML_CUSTOMER),
        fenced("html", HTML_ALERT),
        fenced("python", PY_CODE),
        '<audit event="order.created" actor="system" order_id="4242"/>',
        fenced("json", json.dumps(JOB, ensure_ascii=False, indent=2)),
    ]
    message1 = interleave(segments1, blocks1)
    result1 = run_case(
        "case1_ru_mixed",
        message1,
        ["json", "yaml", "csv", "xml", "html", "code", "xml", "json"],
    )
    assert result1.data[0].value == ORDER
    assert isinstance(result1.data[1].value, list) and len(result1.data[1].value) == 3
    assert len(result1.data[2].value) == 150
    assert result1.data[2].value[0]["id"] == "1"
    assert result1.data[3].value.startswith('<customer id="C-1042">')
    assert result1.data[4].value.startswith('<div class="alert">')
    assert "def calculate_fee" in result1.data[5].value
    assert result1.data[6].value == '<audit event="order.created" actor="system" order_id="4242"/>'
    assert result1.data[7].value == JOB

    # Case 2: long English prompt, raw JSON array, raw HTML, CSV/JS/YAML.
    segments2 = [long_text(EN_PARAGRAPHS, 10000, f"EN2-{index}") for index in range(7)]
    blocks2 = [
        fenced("json", json.dumps(ORDER, ensure_ascii=False, indent=2)),
        json.dumps(ORDER_LINES, ensure_ascii=False),
        HTML_INVOICE,
        fenced("csv", make_csv(200, offset=5000)),
        fenced("javascript", JS_CODE),
        fenced("yaml", YAML_EN),
    ]
    message2 = interleave(segments2, blocks2)
    result2 = run_case(
        "case2_en_mixed",
        message2,
        ["json", "json", "html", "csv", "code", "yaml"],
    )
    assert result2.data[0].value == ORDER
    assert result2.data[1].value == ORDER_LINES
    assert result2.data[2].value.startswith('<div class="invoice">')
    assert len(result2.data[3].value) == 200
    assert "function calculateFee" in result2.data[4].value
    assert len(result2.data[5].value) == 2

    # Case 3: 30 mixed blocks separated by short text blocks and long prefix/suffix.
    segments3 = [long_text(RU_PARAGRAPHS, 20000, "RU3-prefix")]
    segments3.extend(long_text(RU_PARAGRAPHS, 500, f"RU3-{index}") for index in range(29))
    segments3.append(long_text(RU_PARAGRAPHS, 20000, "RU3-suffix"))
    blocks3: list[str] = []
    formats3: list[str] = []
    for index in range(30):
        kind = ["json", "xml", "yaml", "csv", "html", "code"][index % 6]
        if kind == "json":
            block = fenced("json", json.dumps({"index": index, "name": f"item-{index}"}))
        elif kind == "xml":
            block = fenced("xml", f'<root><item index="{index}">item-{index}</item></root>')
        elif kind == "yaml":
            block = fenced("yaml", f"index: {index}\nname: item-{index}")
        elif kind == "csv":
            block = fenced("csv", f"id,name\n{index},item-{index}")
        elif kind == "html":
            block = fenced("html", f"<section><p>item {index}</p></section>")
        else:
            block = fenced("python", f"print('item-{index}')")
        blocks3.append(block)
        formats3.append(kind)
    message3 = interleave(segments3, blocks3)
    result3 = run_case("case3_30_blocks", message3, formats3)
    assert len(result3.data) == 30
    assert len(result3.text_segments) == 31
    assert len(result3.parts) == 61

    # Case 4: near-limit prompt (~700k chars), three blocks.
    segments4 = [long_text(EN_PARAGRAPHS, 170000, f"EN4-{index}") for index in range(4)]
    blocks4 = [
        fenced("json", json.dumps(JOB, ensure_ascii=False, indent=2)),
        fenced("yaml", YAML_EN),
        fenced("csv", make_csv(500, offset=10000)),
    ]
    message4 = interleave(segments4, blocks4)
    result4 = run_case("case4_700k_chars", message4, ["json", "yaml", "csv"])
    assert len(result4.data[2].value) == 500

    tracemalloc.start()
    separate(message4)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"case4_peak_memory: {peak / (1024 * 1024):.1f} MiB")


if __name__ == "__main__":
    main()
