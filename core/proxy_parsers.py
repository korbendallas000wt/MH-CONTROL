#!/usr/bin/env python3
"""
core/proxy_parsers.py v0.1.2
Универсальный парсер URI-ссылок прокси (VMESS, VLESS, SS, Trojan, Hysteria).
✅ Паттерн "Фабрика" + "Стратегия".
✅ Конвертация в формат, максимально приближенный к YAML-конфигу Mihomo.
✅ Защита от аномалий (кривые генераторы подписок).
✅ Строгая валидация: возврат None, если не удалось извлечь server или port.
🆕 v0.1.2: Фикс регистрации base64 в urlparse (hostname → lowercase).
           Теперь аномалии vless:// с VMESS JSON корректно распознаются.
"""
import base64
import json
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from urllib.parse import urlparse, parse_qs, unquote

# ============================================================================
# 🛠️ ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================================

def _b64decode(s: str) -> str:
    """Безопасное декодирование base64 с восстановлением padding."""
    if not s:
        return ""
    s = s.strip()
    s += "=" * (-len(s) % 4)
    try:
        return base64.b64decode(s, validate=False).decode('utf-8', errors='ignore')
    except Exception:
        return ""

def _clean_dict(d: Dict[str, Any]) -> Dict[str, Any]:
    """Удаляет None, пустые строки и пустые словари/списки для чистоты БД."""
    res = {}
    for k, v in d.items():
        if v is None:
            continue
        if isinstance(v, str) and v == "":
            continue
        if isinstance(v, (dict, list)) and not v:
            continue
        res[k] = v
    return res

def _extract_payload(uri: str) -> str:
    """Извлекает payload после '://' и отрезает ?query#fragment."""
    if "://" not in uri:
        return ""
    payload = uri.split("://", 1)[1]
    if "?" in payload:
        payload = payload.split("?", 1)[0]
    if "#" in payload:
        payload = payload.split("#", 1)[0]
    return payload

def _extract_netloc(uri: str) -> str:
    """
    Извлекает netloc (часть между :// и первым /?#) БЕЗ изменения регистра.
    Это нужно, потому что urlparse().hostname приводит к lowercase,
    что ломает base64-декодирование.
    """
    if "://" not in uri:
        return ""
    rest = uri.split("://", 1)[1]
    # Отрезаем path, query, fragment
    for sep in ("/", "?", "#"):
        if sep in rest:
            rest = rest.split(sep, 1)[0]
    return rest

# ============================================================================
# 🏗️ БАЗОВЫЙ КЛАСС
# ============================================================================

class BaseParser(ABC):
    """Абстрактный базовый класс для всех парсеров."""

    @abstractmethod
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        """
        Парсит URI-ссылку.
        :return: Словарь в формате Mihomo или None, если server/port не найдены.
        """
        pass

# ============================================================================
# 🟢 VMESS PARSER
# ============================================================================

class VmessParser(BaseParser):
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        try:
            payload = _extract_payload(uri)
            json_str = _b64decode(payload)
            if not json_str:
                return None

            data = json.loads(json_str)

            server = data.get("add")
            port = data.get("port")
            if not server or not port:
                return None
            try:
                port = int(port)
            except (ValueError, TypeError):
                return None

            res = {
                "name": data.get("ps"),
                "type": "vmess",
                "server": server,
                "port": port,
                "uuid": data.get("id"),
                "alterId": int(data.get("aid", 0)),
                "cipher": data.get("scy", "auto"),
                "network": data.get("net", "tcp"),
                "tls": data.get("tls") == "tls",
                "sni": data.get("sni"),
                "skip-cert-verify": data.get("verify") is False,
                "udp": True
            }

            net = res["network"]
            if net == "ws":
                res["ws-opts"] = {
                    "path": data.get("path", ""),
                    "headers": {"Host": data.get("host", "")}
                }
            elif net == "grpc":
                res["grpc-opts"] = {"grpc-service-name": data.get("path", "")}
            elif net == "h2":
                res["h2-opts"] = {
                    "host": [data.get("host")] if data.get("host") else [],
                    "path": data.get("path", "")
                }
            elif net == "tcp" and data.get("type") == "http":
                res["network"] = "tcp"
                res["obfs"] = "http"
                res["obfs-host"] = data.get("host", "")
                res["obfs-path"] = data.get("path", "")

            return _clean_dict(res)
        except Exception:
            return None

# ============================================================================
# 🔵 VLESS PARSER
# ============================================================================

class VlessParser(BaseParser):
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        try:
            parsed = urlparse(uri)
            uuid = unquote(parsed.username or "")
            server = parsed.hostname
            port = parsed.port
            name = unquote(parsed.fragment)

            if not server or not port:
                return None

            params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            security = params.get("security", "")

            res = {
                "name": name,
                "type": "vless",
                "server": server,
                "port": int(port),
                "uuid": uuid,
                "network": params.get("type", "tcp"),
                "flow": params.get("flow"),
                "tls": security in ("tls", "reality", "xtls"),
                "sni": params.get("sni") or params.get("host"),
                "alpn": params.get("alpn", "").split(",") if params.get("alpn") else None,
                "skip-cert-verify": params.get("allowInsecure") in ("1", "true"),
                "udp": True
            }

            if security == "reality":
                res["reality-opts"] = {
                    "public-key": params.get("pbk"),
                    "short-id": params.get("sid")
                }

            net = res["network"]
            if net == "ws":
                res["ws-opts"] = {
                    "path": params.get("path", ""),
                    "headers": {"Host": params.get("host", "")}
                }
            elif net == "grpc":
                res["grpc-opts"] = {"grpc-service-name": params.get("serviceName", "")}
            elif net == "http":
                res["http-opts"] = {
                    "path": params.get("path", "/").split(","),
                    "headers": {"Host": params.get("host", "").split(",")}
                }
            elif net == "httpupgrade":
                res["httpupgrade-opts"] = {
                    "path": params.get("path", ""),
                    "host": params.get("host", "")
                }
            elif net == "xhttp":
                res["xhttp-opts"] = {
                    "path": params.get("path", ""),
                    "host": params.get("host", ""),
                    "mode": params.get("mode", "")
                }

            return _clean_dict(res)
        except Exception:
            return None

# ============================================================================
# 🟤 TROJAN PARSER
# ============================================================================

class TrojanParser(BaseParser):
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        try:
            parsed = urlparse(uri)
            password = unquote(parsed.username or "")
            server = parsed.hostname
            port = parsed.port
            name = unquote(parsed.fragment)

            if not server or not port:
                return None

            params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

            res = {
                "name": name,
                "type": "trojan",
                "server": server,
                "port": int(port),
                "password": password,
                "sni": params.get("sni") or server,
                "alpn": params.get("alpn", "").split(",") if params.get("alpn") else None,
                "skip-cert-verify": params.get("allowInsecure") in ("1", "true"),
                "udp": True
            }

            net = params.get("type")
            if net:
                res["network"] = net
                if net == "ws":
                    res["ws-opts"] = {
                        "path": params.get("path", ""),
                        "headers": {"Host": params.get("host", "")}
                    }
                elif net == "grpc":
                    res["grpc-opts"] = {"grpc-service-name": params.get("serviceName", "")}

            return _clean_dict(res)
        except Exception:
            return None

# ============================================================================
# 🟡 SHADOWSOCKS PARSER
# ============================================================================

class ShadowsocksParser(BaseParser):
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        try:
            parsed = urlparse(uri)
            name = unquote(parsed.fragment)
            server = parsed.hostname
            port = parsed.port

            if not server or not port:
                return None

            userinfo = parsed.username
            if userinfo:
                decoded = _b64decode(userinfo)
                if ":" in decoded:
                    method, password = decoded.split(":", 1)
                else:
                    return self._parse_legacy(uri)
            else:
                return self._parse_legacy(uri)

            res = {
                "name": name,
                "type": "ss",
                "server": server,
                "port": int(port),
                "cipher": method,
                "password": password,
                "udp": True
            }

            params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            plugin_str = params.get("plugin")
            if plugin_str:
                parts = plugin_str.split(";")
                plugin_name = parts[0]
                plugin_opts = {}
                for p in parts[1:]:
                    if "=" in p:
                        k, v = p.split("=", 1)
                        plugin_opts[k] = v
                res["plugin"] = plugin_name
                res["plugin-opts"] = plugin_opts

            return _clean_dict(res)
        except Exception:
            return None

    def _parse_legacy(self, uri: str) -> Optional[Dict[str, Any]]:
        """Парсинг устаревшего формата: ss://base64(method:password@server:port)"""
        try:
            payload = _extract_payload(uri)
            name = ""
            if "#" in payload:
                payload, name = payload.rsplit("#", 1)
                name = unquote(name)

            decoded = _b64decode(payload)
            if "@" not in decoded:
                return None

            method_pwd, host_port = decoded.rsplit("@", 1)
            if ":" not in method_pwd or ":" not in host_port:
                return None

            method, password = method_pwd.split(":", 1)
            server, port = host_port.rsplit(":", 1)

            return _clean_dict({
                "name": name,
                "type": "ss",
                "server": server,
                "port": int(port),
                "cipher": method,
                "password": password,
                "udp": True
            })
        except Exception:
            return None

# ============================================================================
# 🟣 HYSTERIA PARSER
# ============================================================================

class HysteriaParser(BaseParser):
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        try:
            parsed = urlparse(uri)
            scheme = parsed.scheme.lower()
            server = parsed.hostname
            port = parsed.port
            name = unquote(parsed.fragment)

            if not server or not port:
                return None

            params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

            if scheme in ("hysteria2", "hy2"):
                password = unquote(parsed.username or "")
                res = {
                    "name": name,
                    "type": "hysteria2",
                    "server": server,
                    "port": int(port),
                    "password": password,
                    "sni": params.get("sni"),
                    "alpn": params.get("alpn", "").split(",") if params.get("alpn") else None,
                    "skip-cert-verify": params.get("insecure") in ("1", "true"),
                    "udp": True
                }
                obfs = params.get("obfs")
                if obfs and obfs.lower() != "none":
                    res["obfs"] = obfs
                    res["obfs-password"] = params.get("obfs-password", "")
            else:  # hysteria (v1)
                auth_b64 = params.get("auth", "")
                password = _b64decode(auth_b64) if auth_b64 else unquote(parsed.username or "")
                res = {
                    "name": name,
                    "type": "hysteria",
                    "server": server,
                    "port": int(port),
                    "auth": password,
                    "sni": params.get("sni"),
                    "alpn": params.get("alpn", "").split(",") if params.get("alpn") else None,
                    "skip-cert-verify": params.get("insecure") in ("1", "true"),
                    "udp": True
                }
                if params.get("obfs"):
                    res["obfs"] = params.get("obfs")

            return _clean_dict(res)
        except Exception:
            return None

# ============================================================================
# 🏭 FACTORY
# ============================================================================

def _try_decode_vmess_json(s: str) -> Optional[dict]:
    """Пытается декодировать строку как base64 VMESS JSON. Возвращает dict или None."""
    if not s:
        return None
    json_str = _b64decode(s)
    if not json_str:
        return None
    try:
        data = json.loads(json_str)
        if isinstance(data, dict) and "add" in data and "id" in data and "net" in data:
            return data
    except Exception:
        pass
    return None



# ============================================================================
# 🟢 SIMPLE PROXY PARSER (ip:port, ip:port:user:pass)
# ============================================================================

class SimpleProxyParser(BaseParser):
    """Парсер для простых форматов без схемы (ip:port, ip:port:user:pass)."""
    
    def parse(self, line: str) -> Optional[Dict[str, Any]]:
        try:
            line = line.strip()
            if not line or line.startswith('#'):
                return None
            
            # Формат: ip:port или ip:port:user:pass
            parts = line.split(':')
            if len(parts) < 2:
                return None
            
            ip = parts[0]
            try:
                port = int(parts[1])
            except (ValueError, IndexError):
                return None
            
            username = None
            password = None
            if len(parts) >= 4:
                username = parts[2]
                password = parts[3]
            
            # Генерируем имя из IP и порта
            name = f"{ip.replace('.', '_')}_{port}"
            
            res = {
                "name": name,
                "type": "socks5",  # По умолчанию SOCKS5
                "server": ip,
                "port": port,
                "udp": True
            }
            
            if username and password:
                res["username"] = username
                res["password"] = password
            
            return _clean_dict(res)
        except Exception:
            return None



# ============================================================================
# 🟠 SOCKS5 PARSER (socks5://user:pass@ip:port)
# ============================================================================

class Socks5Parser(BaseParser):
    """Парсер для URI-формата socks5://[user:pass@]ip:port"""
    
    def parse(self, uri: str) -> Optional[Dict[str, Any]]:
        try:
            parsed = urlparse(uri)
            server = parsed.hostname
            port = parsed.port
            name = unquote(parsed.fragment) if parsed.fragment else None

            if not server or not port:
                return None

            # Генерируем имя из IP и порта, если не указано
            if not name:
                name = f"{server.replace('.', '_')}_{port}"

            res = {
                "name": name,
                "type": "socks5",
                "server": server,
                "port": int(port),
                "udp": True
            }

            # Если есть авторизация
            if parsed.username:
                res["username"] = unquote(parsed.username)
            if parsed.password:
                res["password"] = unquote(parsed.password)

            return _clean_dict(res)
        except Exception:
            return None

class ParserFactory:
    """Фабрика парсеров с защитой от аномалий URI."""

    @staticmethod
    def get_parser(uri: str) -> Optional[BaseParser]:
        if not uri or "://" not in uri:
            # Простой формат ip:port или ip:port:user:pass
            if uri and ':' in uri and uri.count(':') >= 1:
                return SimpleProxyParser()
            return None

        scheme = uri.split("://", 1)[0].lower()

        # 🆕 ЗАЩИТА ОТ АНОМАЛИЙ: Кривые генераторы иногда пихают VMESS JSON в VLESS схему
        if scheme == "vless":
            # 🆕 v0.1.2: Проверяем СЫРОЙ netloc (без lowercase от urlparse)
            netloc = _extract_netloc(uri)
            if _try_decode_vmess_json(netloc):
                return VmessParser()

            # Также проверяем username (для формата vless://base64@host:port)
            parsed = urlparse(uri)
            if parsed.username and _try_decode_vmess_json(parsed.username):
                return VmessParser()

            return VlessParser()

        parsers = {
            "vmess": VmessParser,
            "trojan": TrojanParser,
            "ss": ShadowsocksParser,
            "hysteria2": HysteriaParser,
            "hy2": HysteriaParser,
            "hysteria": HysteriaParser,
            "socks5": Socks5Parser,
            "socks": Socks5Parser,
        }

        parser_cls = parsers.get(scheme)
        return parser_cls() if parser_cls else None

# ============================================================================
# 🧪 МИКРО-ТЕСТ
# ============================================================================
if __name__ == "__main__":
    test_uris = [
        "vmess://eyJhZGQiOiAiMS4yLjMuNCIsICJwb3J0IjogNDQzLCAiaWQiOiAidXVpZC0xMjMiLCAiYWlkIjogMCwgInNjeSI6ICJhdXRvIiwgIm5ldCI6ICJ3cyIsICJwYXRoIjogIi9wYXRoIiwgImhvc3QiOiAidGVzdC5jb20iLCAidGxzIjogInRscyIsICJwcyI6ICJUZXN0IFZtZXNzIn0=",
        "vless://uuid-123@1.2.3.4:443?type=ws&security=tls&host=test.com&path=/path&sni=test.com#Test+Vless",
        "trojan://password123@1.2.3.4:443?sni=test.com&allowInsecure=1#Test+Trojan",
        "ss://Y2hhY2hhMjAtaWV0Zi1wb2x5MTMwNTpwYXNzd29yZDEyMw==@1.2.3.4:8388#Test+SS",
        "hysteria2://pass@1.2.3.4:443?sni=test.com&insecure=1#Test+Hy2",
        "vless://eyJhZGQiOiAiMS4yLjMuNCIsICJwb3J0IjogNDQzLCAiaWQiOiAidXVpZC0xMjMiLCAiYWlkIjogMCwgInNjeSI6ICJhdXRvIiwgIm5ldCI6ICJ3cyIsICJwYXRoIjogIi9wYXRoIiwgImhvc3QiOiAidGVzdC5jb20iLCAidGxzIjogInRscyIsICJwcyI6ICJBbm9tYWx5IFZtZXNzIn0="
    ]

    for uri in test_uris:
        parser = ParserFactory.get_parser(uri)
        if parser:
            res = parser.parse(uri)
            if res:
                print(f"✅ [{parser.__class__.__name__}] {res.get('name')} -> {res.get('server')}:{res.get('port')}")
            else:
                print(f"⚠️ [{parser.__class__.__name__}] parse() returned None | URI: {uri[:50]}...")
        else:
            print(f"❌ Parser not found for: {uri[:30]}...")
