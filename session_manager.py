import json
import os
import hashlib
from datetime import datetime
from config import SESSIONS_DIR
import logger


class SessionManager:
    """Save and load session data (cookies, tokens, spin cooldowns) per account"""

    def __init__(self, account_login: str):
        safe_name = hashlib.md5(account_login.encode()).hexdigest()[:12]
        self.session_file = os.path.join(SESSIONS_DIR, f"{safe_name}.json")
        self.account_login = account_login
        self.data: dict = self._load()

    def _load(self) -> dict:
        if os.path.exists(self.session_file):
            try:
                with open(self.session_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                logger.info(f"Session loaded from cache", self.account_login)
                return data
            except (json.JSONDecodeError, IOError):
                logger.warn(f"Corrupted session file, creating new", self.account_login)
        return {}

    def save(self):
        self.data["updated_at"] = datetime.now().isoformat()
        with open(self.session_file, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)

    # --- Cookies ---
    def get_cookies(self) -> dict:
        return self.data.get("cookies", {})

    def set_cookies(self, cookies: dict):
        self.data["cookies"] = cookies
        self.save()

    # --- Degen auth token ---
    def get_auth_token(self) -> str | None:
        return self.data.get("auth_token")

    def set_auth_token(self, token: str):
        self.data["auth_token"] = token
        self.save()

    # --- Spin cooldown ---
    def get_next_spin_at(self) -> str | None:
        return self.data.get("next_spin_at")

    def set_next_spin_at(self, next_spin: str | None):
        self.data["next_spin_at"] = next_spin
        self.save()

    def can_spin(self) -> bool:
        nsa = self.get_next_spin_at()
        if not nsa:
            return True
        try:
            next_spin = datetime.fromisoformat(nsa.replace("Z", "+00:00"))
            return datetime.now(next_spin.tzinfo) >= next_spin
        except (ValueError, TypeError):
            return True

    # --- User info ---
    def get_user_id(self) -> str | None:
        return self.data.get("user_id")

    def set_user_id(self, uid: str):
        self.data["user_id"] = uid
        self.save()

    def get_points(self) -> int:
        return self.data.get("points", 0)

    def set_points(self, points: int):
        self.data["points"] = points
        self.save()

    def is_onboarded(self) -> bool:
        return self.data.get("onboarded", False)

    def set_onboarded(self, v: bool):
        self.data["onboarded"] = v
        self.save()

    def has_wallet(self) -> bool:
        return self.data.get("wallet_connected", False)

    def set_wallet_connected(self, v: bool):
        self.data["wallet_connected"] = v
        self.save()

    def get_completed_tasks(self) -> list[str]:
        return self.data.get("completed_tasks", [])

    def add_completed_task(self, task_id: str):
        tasks = self.get_completed_tasks()
        if task_id not in tasks:
            tasks.append(task_id)
            self.data["completed_tasks"] = tasks
            self.save()

    def is_authenticated(self) -> bool:
        """Check if we have valid session data"""
        return bool(self.get_cookies())

    def clear(self):
        self.data = {}
        self.save()
