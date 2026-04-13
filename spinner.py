"""
Fortune wheel spinner module with cooldown tracking
"""
import time
from datetime import datetime, timezone

from degen_api import DegenAPI
from session_manager import SessionManager
import logger


class Spinner:
    def __init__(self, api: DegenAPI, session_mgr: SessionManager, account_name: str = ""):
        self.api = api
        self.sm = session_mgr
        self.acc = account_name

    def check_and_spin(self) -> dict | None:
        """
        Check if spin is available and spin if possible.
        Returns spin result or None
        """
        # Check local cooldown first
        if not self.sm.can_spin():
            next_spin = self.sm.get_next_spin_at()
            logger.warn(f"Spin on cooldown until: {next_spin}", self.acc)
            return None

        # Check server-side status
        status = self.api.get_spin_status()
        if not status or not status.get("success"):
            logger.error("Failed to get spin status", self.acc)
            return None

        if not status.get("canSpin", False):
            next_spin = status.get("nextSpinAt")
            self.sm.set_next_spin_at(next_spin)
            logger.warn(f"Cannot spin yet. Next spin at: {next_spin}", self.acc)
            return None

        # Do the spin!
        logger.info("🎰 Spinning the wheel...", self.acc)
        result = self.api.spin()

        if result and result.get("success"):
            next_spin = result.get("nextSpinAt")
            new_balance = result.get("newBalance", 0)

            self.sm.set_next_spin_at(next_spin)
            self.sm.set_points(new_balance)
            return result

        return None

    def get_cooldown_info(self) -> str:
        """Get human-readable cooldown info"""
        next_spin = self.sm.get_next_spin_at()
        if not next_spin:
            return "Ready to spin!"

        try:
            nst = datetime.fromisoformat(next_spin.replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            diff = nst - now

            if diff.total_seconds() <= 0:
                return "Ready to spin!"

            hours = int(diff.total_seconds() // 3600)
            minutes = int((diff.total_seconds() % 3600) // 60)
            return f"Next spin in {hours}h {minutes}m"
        except (ValueError, TypeError):
            return "Unknown cooldown"
