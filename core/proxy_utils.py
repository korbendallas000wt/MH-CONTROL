#!/usr/bin/env python3
"""
core/proxy_utils.py v0.3.1 (Circular Import Fix)
Только утилиты форматирования и константы.
✅ Удалён импорт из mihomo_api, вызывавший циклическую зависимость.
"""
import time
from typing import Union

HOST_CHECK_SERVICES = {
    "🇷🇺 Be1.ru": "https://be1.ru/stat/{}",
    "🇷🇺 Check-Host": "https://check-host.cc/ru?host={}",
    "🌐 VirusTotal": "https://www.virustotal.com/gui/search/{}",
    "🌐 WHOIS": "https://who.is/whois/{}",
    "🇨🇳 Chinaz": "https://ip.chinaz.com/{}",
    "🇨🇳 IP.cn": "https://www.ip.cn/ip/{}.html"
}

IGNORE_NAMES = {
    "DIRECT", "REJECT", "—", "COMPATIBLE", "GLOBAL", "Proxy",
    "🔰 Proxy", "♻️ Auto", "🚀 Select", "🌍 Прокси", "URLTest", "Fallback"
}

def _fmt_bytes(b: int) -> str:
    """Форматирование размера в байтах в читаемый вид."""
    if b < 1024:
        return f"{b}B"
    if b < 1024**2:
        return f"{b/1024:.1f}KB"
    if b < 1024**3:
        return f"{b/1024**2:.1f}MB"
    return f"{b/1024**3:.2f}GB"

def _fmt_duration(iso: str) -> str:
    """Форматирование ISO-даты в читаемую длительность (например, '5m 30s')."""
    try:
        if not iso:
            return "—"
        diff = int(time.time() - time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")))
        m, s = divmod(diff, 60)
        return f"{m}m {s}s" if m > 0 else f"{s}s"
    except (ValueError, TypeError, OverflowError):
        return "—"
