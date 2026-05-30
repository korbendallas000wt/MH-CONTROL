#!/usr/bin/env python3
"""
core/proxy_utils.py v0.1.0
Общие утилиты для MH-CONTROL.
"""
from PyQt6.QtWidgets import QMenu
import webbrowser, time, requests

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
    if b < 1024: return f"{b}B"
    if b < 1024**2: return f"{b/1024:.1f}KB"
    if b < 1024**3: return f"{b/1024**2:.1f}MB"
    return f"{b/1024**3:.2f}GB"

def _fmt_duration(iso: str) -> str:
    try:
        if not iso: return "—"
        start = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
        diff = int(time.time() - start)
        m, s = divmod(diff, 60)
        return f"{m}m {s}s" if m > 0 else f"{s}s"
    except: return "—"
