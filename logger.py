import os
import sys
from datetime import datetime


class Colors:
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    GRAY = "\033[90m"
    BOLD = "\033[1m"
    RESET = "\033[0m"
    BG_RED = "\033[41m"
    BG_GREEN = "\033[42m"
    BG_YELLOW = "\033[43m"


# Debug mode flag — set to False for clean professional output
DEBUG = False

# Wins log file path
WINS_LOG = os.path.join(os.path.dirname(__file__), "data", "wins.log")
SPINS_LOG = os.path.join(os.path.dirname(__file__), "data", "spins.log")


def _ts():
    return datetime.now().strftime("%H:%M:%S")


def _full_ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _log(color: str, tag: str, account: str, msg: str):
    prefix = f"{Colors.WHITE}[{_ts()}]{Colors.RESET}"
    acc = f"{Colors.CYAN}[{account}]{Colors.RESET}" if account else ""
    label = f"{color}[{tag}]{Colors.RESET}"
    print(f"{prefix} {label} {acc} {msg}")
    sys.stdout.flush()


def _append_to_file(path: str, line: str):
    """Append a line to a log file"""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def info(msg: str, account: str = ""):
    _log(Colors.BLUE, "INFO", account, msg)


def success(msg: str, account: str = ""):
    _log(Colors.GREEN, "OK", account, msg)


def warn(msg: str, account: str = ""):
    _log(Colors.YELLOW, "WARN", account, msg)


def error(msg: str, account: str = ""):
    _log(Colors.RED, "ERR", account, msg)


def debug(msg: str, account: str = ""):
    """Debug log — only shows when DEBUG=True"""
    if DEBUG:
        _log(Colors.GRAY, "DBG", account, f"{Colors.GRAY}{msg}{Colors.RESET}")


def win(msg: str, account: str = ""):
    """Special highlight for big wins (WL, merch, 750+ hats)"""
    prefix = f"{Colors.WHITE}[{_ts()}]{Colors.RESET}"
    acc = f"{Colors.CYAN}[{account}]{Colors.RESET}" if account else ""
    label = f"{Colors.BOLD}{Colors.BG_RED}{Colors.WHITE} 🎉 WIN 🎉 {Colors.RESET}"
    print(f"{prefix} {label} {acc} {Colors.BOLD}{Colors.RED}{msg}{Colors.RESET}")
    sys.stdout.flush()
    # Log to wins file
    _append_to_file(WINS_LOG, f"[{_full_ts()}] [{account}] {msg}")


def spin_result(label: str, points: int, prize_type: str, account: str = ""):
    """Display spin result and log all spins to file"""
    # Log EVERY spin to spins.log
    _append_to_file(
        SPINS_LOG,
        f"[{_full_ts()}] [{account}] {label} | {points} pts | type: {prize_type}"
    )

    # Highlight big wins in console AND wins.log
    if prize_type in ("merch", "whitelist", "wl") or points >= 750:
        win(f"🎰 JACKPOT: {label} (type: {prize_type}) 🎉🎉🎉", account)
    elif prize_type == "multiplier" or points >= 500:
        _log(
            Colors.YELLOW + Colors.BOLD, "🎰 BIG",
            account,
            f"{Colors.BOLD}{Colors.YELLOW}🎰 {label} (+{points} pts) — NICE!{Colors.RESET}"
        )
        _append_to_file(WINS_LOG, f"[{_full_ts()}] [{account}] 🎰 BIG: {label} (+{points} pts)")
    elif points >= 100:
        success(f"🎰 Spin: {label} (+{points} pts)", account)
    else:
        info(f"🎰 Spin: {label} (+{points} pts)", account)


def task_complete(task_name: str, points: int, account: str = ""):
    success(f"✅ Task '{task_name}' completed (+{points} pts)", account)


def banner():
    print(f"""{Colors.MAGENTA}{Colors.BOLD}
╔══════════════════════════════════════════╗
║         🎩 DegenCombater v1.0 🎩         ║
║      dream.degen.tips farming tool       ║
╚══════════════════════════════════════════╝{Colors.RESET}
""")
