#!/usr/bin/env python3
"""core/proxy_utils.py v0.2.0 | Утилиты + единый API-клиент"""
import socket, time, requests
from typing import Optional, Dict, List

HOST_CHECK_SERVICES = {
    "🇷🇺 Be1.ru": "https://be1.ru/stat/{}", "🇷🇺 Check-Host": "https://check-host.cc/ru?host={}",
    "🌐 VirusTotal": "https://www.virustotal.com/gui/search/{}", "🌐 WHOIS": "https://who.is/whois/{}",
    "🇨🇳 Chinaz": "https://ip.chinaz.com/{}", "🇨🇳 IP.cn": "https://www.ip.cn/ip/{}.html"
}
IGNORE_NAMES = {"DIRECT","REJECT","—","COMPATIBLE","GLOBAL","Proxy","🔰 Proxy","♻️ Auto","🚀 Select","🌍 Прокси","URLTest","Fallback"}

def _fmt_bytes(b: int) -> str:
    if b < 1024: return f"{b}B"
    if b < 1024**2: return f"{b/1024:.1f}KB"
    if b < 1024**3: return f"{b/1024**2:.1f}MB"
    return f"{b/1024**3:.2f}GB"

def _fmt_duration(iso: str) -> str:
    try:
        if not iso: return "—"
        diff = int(time.time() - time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")))
        m, s = divmod(diff, 60); return f"{m}m {s}s" if m > 0 else f"{s}s"
    except: return "—"

class APIClient:
    API_BASE = "http://127.0.0.1:9090"
    HEADERS = {} # Добавишь Bearer позже, если нужно

    @classmethod
    def _req(cls, ep: str, params: dict = None, retries: int = 2, timeout: float = 3.0) -> Optional[requests.Response]:
        url = f"{cls.API_BASE}{ep}"
        for i in range(retries + 1):
            try:
                r = requests.get(url, headers=cls.HEADERS, params=params,
                                 proxies={"http": None, "https": None}, timeout=timeout)
                if r.status_code == 200: return r
                if 500 <= r.status_code < 600 and i < retries: time.sleep(0.5); continue
                return r
            except requests.RequestException:
                if i < retries: time.sleep(0.5); continue
                return None
        return None

    @classmethod
    def get_connections(cls) -> list:
        r = cls._req("/connections"); return r.json().get("connections", []) if r else []
    @classmethod
    def get_proxy_info(cls, slug: str) -> dict:
        r = cls._req(f"/proxies/{slug}"); return r.json() if r else {}
    @classmethod
    def get_delay(cls, slug: str, url: str = "http://cp.cloudflare.com", timeout: int = 3) -> int:
        r = cls._req(f"/proxies/{slug}/delay", params={"url": url, "timeout": timeout*1000}, timeout=timeout+2)
        return r.json().get("delay", 0) if r and r.status_code == 200 else 0
    @classmethod
    def get_providers(cls) -> dict:
        r = cls._req("/providers/proxies"); return r.json().get("providers", {}) if r else {}
    @classmethod
    def check_tcp_alive(cls, ip: str, port: int, timeout: float = 1.5) -> bool:
        try:
            with socket.create_connection((ip, int(port)), timeout=timeout) as _: return True
        except: return False
    @classmethod
    def fetch_geo(cls, ip: str) -> dict:
        try:
            r = requests.get(f"http://ip-api.com/json/{ip}", timeout=5, proxies={"http": None, "https": None})
            return r.json() if r.status_code == 200 else {}
        except: return {}
