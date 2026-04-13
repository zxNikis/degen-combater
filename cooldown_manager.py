import json
import os
import time

COOLDOWNS_FILE = os.path.join(os.path.dirname(__file__), "data", "cooldowns.json")

def _load_cooldowns() -> dict:
    if os.path.exists(COOLDOWNS_FILE):
        try:
            with open(COOLDOWNS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def _save_cooldowns(data: dict):
    try:
        os.makedirs(os.path.dirname(COOLDOWNS_FILE), exist_ok=True)
        with open(COOLDOWNS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass

def is_dream_on_cooldown(account_name: str) -> bool:
    data = _load_cooldowns()
    cd_until = data.get(account_name, {}).get("dream_cooldown_until", 0)
    return time.time() < cd_until
    
def get_dream_cooldown_time_left(account_name: str) -> str:
    data = _load_cooldowns()
    cd_until = data.get(account_name, {}).get("dream_cooldown_until", 0)
    left = cd_until - time.time()
    if left > 0:
        val = int(left)
        h = val // 3600
        m = (val % 3600) // 60
        return f"{h}h {m}m"
    return "0m"

def set_dream_cooldown(account_name: str, wait_hours: int = 19):
    data = _load_cooldowns()
    if account_name not in data:
        data[account_name] = {}
    data[account_name]["dream_cooldown_until"] = time.time() + (wait_hours * 3600)
    _save_cooldowns(data)
