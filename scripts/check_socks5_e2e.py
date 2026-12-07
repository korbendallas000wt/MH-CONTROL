#!/usr/bin/env python3
"""
SOCKS5 E2E валидатор с детальной диагностикой рукопожатия
"""
import socket
import yaml
import time
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

PROVIDER_PATH = Path.home() / ".config" / "mihomo" / "providers" / "non-RU-socks5.yaml"
TARGET_HOST = "www.gstatic.com"
TARGET_PATH = "/generate_204"
TARGET_PORT = 80
TIMEOUT = 3.0
MAX_WORKERS = 16


def check_socks5_e2e(name: str, ip: str, port: int) -> dict:
    """Полная E2E-проверка с детальной диагностикой рукопожатия."""
    result = {
        "name": name, "ip": ip, "port": port,
        "alive": False, "latency": 0,
        "handshake": False,  # прошло ли SOCKS handshake
        "auth_required": False,  # требует ли авторизацию
        "is_socks5": False,  # является ли SOCKS5 сервером
        "error": ""
    }
    s = None
    start = time.time()
    
    try:
        # 1. TCP-connect
        s = socket.create_connection((ip, port), timeout=TIMEOUT)
        s.settimeout(TIMEOUT)
        
        # 2. SOCKS5 handshake (поддержка auth)
        username = None
        password = None
        # TODO: Извлечь из базы или параметров
        
        if username and password:
            # Предлагаем NO_AUTH и USER/PASS
            s.send(b'\x05\x02\x00\x02')  # version 5, 2 methods: NO_AUTH + USER/PASS
        else:
            # Только NO_AUTH
            s.send(b'\x05\x01\x00')
        
        resp = s.recv(2)
        
        if not resp or len(resp) < 2:
            result["error"] = "no response"
            return result
        
        if resp[0] != 0x05:
            result["error"] = f"not SOCKS5 (got 0x{resp[0]:02x})"
            return result
        
        # Рукопожатие прошло! Это SOCKS5 сервер
        result["handshake"] = True
        result["is_socks5"] = True
        
        auth_method = resp[1]
        if auth_method == 0x00:
            # NO_AUTH принят, продолжаем CONNECT
            pass
        elif auth_method == 0x02:
            # Требуется авторизация
            if username and password:
                # Отправляем креды
                auth_req = (
                    b'\x01'  # version
                    + bytes([len(username)]) + username.encode()
                    + bytes([len(password)]) + password.encode()
                )
                s.send(auth_req)
                auth_resp = s.recv(2)
                if not auth_resp or auth_resp[1] != 0x00:
                    result["error"] = "auth failed"
                    return result
                # Авторизация успешна
            else:
                result["auth_required"] = True
                result["error"] = "SOCKS5 (requires login/pass)"
                return result
        elif auth_method == 0xFF:
            result["auth_required"] = True
            result["error"] = "SOCKS5 (no acceptable auth methods)"
            return result
        else:
            result["error"] = f"SOCKS5 (unknown auth: 0x{auth_method:02x})"
            return result
        
        # 3. CONNECT request
        host_bytes = TARGET_HOST.encode()
        connect_req = (
            b'\x05\x01\x00\x03'
            + bytes([len(host_bytes)])
            + host_bytes
            + TARGET_PORT.to_bytes(2, 'big')
        )
        s.send(connect_req)
        resp = s.recv(10)
        if not resp or resp[0] != 0x05 or resp[1] != 0x00:
            status = resp[1] if resp and len(resp) > 1 else -1
            errors = {
                0x01: "general failure",
                0x03: "network unreachable",
                0x04: "host unreachable",
                0x05: "connection refused",
                0x06: "TTL expired",
                0x07: "command not supported",
            }
            result["error"] = errors.get(status, f"CONNECT failed (0x{status:02x})")
            return result
        
        # 4. HTTP через туннель
        http_req = (
            f"GET {TARGET_PATH} HTTP/1.1\r\n"
            f"Host: {TARGET_HOST}\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode()
        s.send(http_req)
        
        http_resp = b""
        try:
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                http_resp += chunk
                if b'\r\n\r\n' in http_resp:
                    break
        except socket.timeout:
            pass
        
        if b'HTTP/' not in http_resp:
            result["error"] = "no HTTP response"
            return result
        
        status_line = http_resp.split(b'\r\n')[0]
        if b'204' not in status_line and b'200' not in status_line:
            result["error"] = f"HTTP {status_line.decode(errors='ignore')}"
            return result
        
        result["alive"] = True
        result["latency"] = int((time.time() - start) * 1000)
        return result
        
    except socket.timeout:
        result["error"] = "timeout"
        return result
    except ConnectionRefusedError:
        result["error"] = "connection refused"
        return result
    except OSError as e:
        result["error"] = f"OS: {e}"
        return result
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        return result
    finally:
        if s:
            try:
                s.close()
            except:
                pass


def load_proxies(path: Path) -> list:
    """Читает YAML провайдера и возвращает список (name, ip, port)."""
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    
    proxies = []
    for p in data.get("proxies", []):
        if p.get("type") in ("socks5", "socks"):
            proxies.append((p["name"], p["server"], p["port"]))
    return proxies


def main():
    if not PROVIDER_PATH.exists():
        print(f"❌ Файл не найден: {PROVIDER_PATH}")
        sys.exit(1)
    
    proxies = load_proxies(PROVIDER_PATH)
    total = len(proxies)
    print(f"📦 Загружено {total} SOCKS5 нод из {PROVIDER_PATH.name}")
    print(f"🔍 Проверка в {MAX_WORKERS} потоков (timeout {TIMEOUT}s)\n")
    
    alive = []
    socks5_servers = []  # ноды, которые ответили как SOCKS5
    auth_required = []   # требуют авторизацию
    dead = []
    done = 0
    
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(check_socks5_e2e, name, ip, port): (name, ip, port)
            for name, ip, port in proxies
        }
        
        for future in as_completed(futures):
            done += 1
            r = future.result()
            
            if r["alive"]:
                alive.append(r)
                status = f"✅ {r['name']:40s} {r['latency']:4d}ms"
            elif r["handshake"]:
                socks5_servers.append(r)
                if r["auth_required"]:
                    auth_required.append(r)
                    status = f"🤝 {r['name']:40s} {r['error']}"
                else:
                    status = f"⚠️  {r['name']:40s} {r['error']}"
            else:
                dead.append(r)
                status = f"❌ {r['name']:40s} {r['error']}"
            
            print(f"[{done:3d}/{total}] {status}")
    
    # Итог
    print(f"\n{'='*60}")
    print(f"📊 Статистика:")
    print(f"   Всего нод:              {total}")
    print(f"   🤝 SOCKS5 серверов:     {len(socks5_servers)} (рукопожатие прошло)")
    print(f"   🔐 Требуют авторизацию: {len(auth_required)}")
    print(f"   ✅ Полностью рабочих:   {len(alive)}")
    print(f"   ❌ Не SOCKS5/не живут:  {len(dead)}")
    
    if alive:
        alive.sort(key=lambda x: x["latency"])
        print(f"\n🏆 Топ-5 самых быстрых:")
        for i, r in enumerate(alive[:5], 1):
            print(f"  {i}. {r['name']:40s} {r['latency']:4d}ms")
        
        # Экспорт живых в отдельный YAML
        output_path = PROVIDER_PATH.parent / "non-RU-socks5-alive.yaml"
        alive_proxies = []
        for r in alive:
            alive_proxies.append({
                "name": r["name"],
                "type": "socks5",
                "server": r["ip"],
                "port": r["port"],
            })
        
        with open(output_path, "w", encoding="utf-8") as f:
            yaml.dump({"proxies": alive_proxies}, f, allow_unicode=True, sort_keys=False)
        
        print(f"\n💾 Живые ноды сохранены в: {output_path}")


if __name__ == "__main__":
    main()
