# nsam-scanner

Тонкая библиотека, выжатая из проекта NSAM: `nmap`-обёртка + XML-парсер и
чистая функция диффа снимков сети. Без базы, без HTTP, без Celery.
Подходит для встраивания в другой проект, где нужно запустить скан и
узнать, что изменилось с прошлого раза.

## Что внутри

- `scan_target(target, ...) -> list[ScannedHost]` — запустить nmap против
  `target` (IP, подсеть, host) и разобрать XML в структуры.
- `run_nmap_scan(target, ...) -> str` — то же самое, но вернуть сырую XML.
- `parse_nmap_xml(xml_text) -> list[ScannedHost]` — разбор уже полученной XML.
- `diff_scans(prev, curr, *, network_id) -> list[ChangeEvent]` — сравнить
  два списка `HostSnapshot` и вернуть события: `HOST_APPEARED`,
  `HOST_DISAPPEARED`, `PORT_OPENED`, `PORT_CLOSED`, `OS_CHANGED`.

`ChangeEvent` — обычный `dataclass`, никакого ORM; храните его в своей
БД как угодно.

## Быстрый пример

```python
from nsam_scanner import HostSnapshot, diff_scans, scan_target

hosts = scan_target("192.168.1.0/24")  # nmap в PATH обязателен

prev = [HostSnapshot(host_id=1, os_info="Linux", ports=[{"port": 22, "protocol": "tcp", "state": "open"}])]
curr = [HostSnapshot(host_id=1, os_info="Linux", ports=[{"port": 22, "protocol": "tcp", "state": "open"},
                                                        {"port": 80, "protocol": "tcp", "state": "open"}])]

for event in diff_scans(prev, curr, network_id=1):
    print(event.event_type, event.host_id, event.new_value)
```

## Требования

- Python ≥ 3.11
- `nmap` в `PATH` (только для `run_nmap_scan`/`scan_target`; `parse_nmap_xml`
  и `diff_scans` работают без него)
- Привилегированные скан-флаги (`-sS`, `-O`) требуют root/CAP_NET_RAW;
  используйте `privileged=False` чтобы переключиться на TCP-connect скан.

## Тесты

```bash
uv sync
uv run pytest
```
