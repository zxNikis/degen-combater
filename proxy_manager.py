import random
import os
from config import PROXIES_FILE
import logger


class ProxyManager:
    def __init__(self):
        self.proxies: list[str] = []
        self._index = 0
        self.load()

    def load(self):
        """Load proxies from file"""
        if not os.path.exists(PROXIES_FILE):
            logger.warn(f"Proxy file not found: {PROXIES_FILE}")
            logger.info("Running without proxies")
            return

        with open(PROXIES_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                # Normalize proxy format
                proxy = self._normalize(line)
                if proxy:
                    self.proxies.append(proxy)

        if self.proxies:
            logger.success(f"Loaded {len(self.proxies)} proxies")
        else:
            logger.warn("No proxies loaded, running without proxies")

    def _normalize(self, proxy: str) -> str | None:
        """
        Normalize proxy to curl_cffi format.
        Supports formats:
          - http://user:pass@host:port
          - socks5://user:pass@host:port
          - host:port:user:pass
          - host:port
          - user:pass@host:port
        """
        proxy = proxy.strip()

        # Already has protocol
        if proxy.startswith(("http://", "https://", "socks5://", "socks4://")):
            return proxy

        parts = proxy.split(":")

        if len(parts) == 2:
            # host:port
            return f"http://{proxy}"
        elif len(parts) == 4:
            # host:port:user:pass
            host, port, user, pwd = parts
            return f"http://{user}:{pwd}@{host}:{port}"
        elif "@" in proxy:
            # user:pass@host:port
            return f"http://{proxy}"
        else:
            logger.warn(f"Unknown proxy format: {proxy}")
            return None

    def get(self) -> str | None:
        """Get next proxy (round-robin)"""
        if not self.proxies:
            return None
        proxy = self.proxies[self._index % len(self.proxies)]
        self._index += 1
        return proxy

    def get_random(self) -> str | None:
        """Get a random proxy"""
        if not self.proxies:
            return None
        return random.choice(self.proxies)

    def get_for_curl(self, proxy: str | None = None) -> dict | None:
        """Get proxy dict for curl_cffi"""
        p = proxy or self.get()
        if not p:
            return None
        return {"http": p, "https": p}

    def count(self) -> int:
        return len(self.proxies)
