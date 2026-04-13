"""
Dream Degen Tips API client using curl_cffi
"""
import io
import struct
import zlib
import time
import random
import json as json_mod
import base64
import curl_cffi
from curl_cffi.requests import Session

from config import API_BASE, SITE_BASE, REFERRAL_CODE, REQUEST_DELAY, RETRY_DELAY, MAX_RETRIES
from fingerprint import get_browser_headers, get_navigation_headers, get_impersonate_target
import logger


class DegenAPI:
    def __init__(self, session: Session, fingerprint: dict, account_name: str = ""):
        self.session = session
        self.fp = fingerprint
        self.acc = account_name
        self.base_headers = get_browser_headers(fingerprint)

    def _delay(self):
        d = random.uniform(*REQUEST_DELAY)
        logger.debug(f"Delay {d:.1f}s", self.acc)
        time.sleep(d)

    def _request(self, method: str, path: str, **kwargs) -> dict | None:
        """Make an API request with retry logic"""
        url = f"{API_BASE}{path}"
        headers = {**self.base_headers, **kwargs.pop("headers", {})}

        for attempt in range(MAX_RETRIES):
            try:
                logger.debug(f"→ {method} {path}", self.acc)

                resp = self.session.request(
                    method, url, headers=headers, **kwargs
                )

                logger.debug(f"← {resp.status_code} ({len(resp.content)} bytes)", self.acc)

                if resp.status_code == 429:
                    wait = RETRY_DELAY * (attempt + 1)
                    logger.warn(f"Rate limited (429): {resp.text[:200]}, waiting {wait}s... (attempt {attempt+1}/{MAX_RETRIES})", self.acc)
                    time.sleep(wait)
                    continue

                if resp.status_code == 200:
                    try:
                        data = resp.json()
                        logger.debug(f"← JSON keys: {list(data.keys()) if isinstance(data, dict) else 'list'}", self.acc)
                        return data
                    except Exception:
                        # Check if base64 encoded
                        text = resp.text
                        try:
                            decoded = base64.b64decode(text).decode("utf-8")
                            data = json_mod.loads(decoded)
                            logger.debug(f"← Base64 decoded, keys: {list(data.keys()) if isinstance(data, dict) else 'list'}", self.acc)
                            return data
                        except Exception:
                            logger.debug(f"← Raw text: {text[:200]}", self.acc)
                            return {"raw": text}
                elif resp.status_code == 204:
                    return {"success": True}
                elif resp.status_code == 401:
                    logger.error(f"Unauthorized (401) on {path} — session expired?", self.acc)
                    return None
                else:
                    logger.error(
                        f"{method} {path} → {resp.status_code}: {resp.text[:300]}",
                        self.acc,
                    )
                    return None
            except Exception as e:
                logger.error(f"Request error on {path}: {type(e).__name__}: {e}", self.acc)
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)

        logger.error(f"All {MAX_RETRIES} attempts failed for {path}", self.acc)
        return None

    def get(self, path: str, **kwargs) -> dict | None:
        return self._request("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> dict | None:
        return self._request("POST", path, **kwargs)

    # ============ REFERRAL ============

    def visit_referral_page(self) -> bool:
        """Visit the referral login page to register the ref code in cookies"""
        logger.info(f"Visiting referral page (ref={REFERRAL_CODE})...", self.acc)
        try:
            headers = get_navigation_headers(self.fp)
            resp = self.session.get(
                f"{SITE_BASE}/login?ref={REFERRAL_CODE}",
                headers=headers,
                allow_redirects=True,
            )
            logger.debug(f"Referral page status: {resp.status_code}", self.acc)
            cookie_dict = self.session.cookies.get_dict()
            logger.debug(f"Cookies after ref visit: {list(cookie_dict.keys())}", self.acc)
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"Failed to visit referral page: {e}", self.acc)
            return False

    # ============ AUTH ============

    def get_me(self) -> dict | None:
        """Get current user info"""
        data = self.get("/api/auth/me")
        if data and data.get("success"):
            user = data.get("user", {})
            points = user.get("points", 0)
            tier = user.get("tier", "?")
            username = user.get("username", "?")
            wallet = user.get("walletAddress", "none")
            stats = user.get("stats", {})
            logger.success(
                f"Auth OK: @{username} | {points} pts | tier: {tier} | "
                f"wallet: {wallet or 'none'} | "
                f"tasks: {stats.get('tasksCompleted', 0)} | "
                f"spins: {stats.get('totalSpins', 0)}",
                self.acc,
            )
            return user
        elif data:
            logger.error(f"Auth failed, response: {data}", self.acc)
        return None

    # ============ WALLET ============

    def connect_wallet(self, address: str) -> bool:
        """Connect a wallet address"""
        self._delay()
        logger.info(f"Connecting wallet {address[:10]}...{address[-6:]}", self.acc)
        data = self.post("/api/users/wallet/connect", json={"address": address})
        if data and data.get("success"):
            logger.success(
                f"Wallet connected! tier: {data.get('tier')}, "
                f"tokenBalance: {data.get('tokenBalance')}, "
                f"holdingSince: {data.get('holdingSince')}",
                self.acc,
            )
            return True
        else:
            logger.error(f"Wallet connect failed: {data}", self.acc)
        return False

    # ============ ONBOARDING ============

    def complete_onboarding(self) -> bool:
        """Complete the onboarding step"""
        self._delay()
        data = self.post("/api/users/onboarding/complete")
        if data and data.get("success"):
            logger.success("Onboarding completed!", self.acc)
            return True
        logger.error(f"Onboarding failed: {data}", self.acc)
        return False

    # ============ SPIN ============

    def get_spin_status(self) -> dict | None:
        """Get spin wheel status (canSpin, nextSpinAt, segments)"""
        data = self.get("/api/spin/status")
        if data and data.get("success"):
            can_spin = data.get("canSpin", False)
            next_at = data.get("nextSpinAt")
            segments = data.get("segments", [])
            logger.debug(
                f"Spin status: canSpin={can_spin}, nextSpinAt={next_at}, "
                f"segments={len(segments)}",
                self.acc,
            )
        return data

    def spin(self) -> dict | None:
        """Spin the fortune wheel"""
        self._delay()
        logger.info("🎰 Spinning the wheel...", self.acc)
        data = self.post("/api/spin")
        if data and data.get("success"):
            result = data.get("result", {})
            label = result.get("label", "?")
            points = result.get("points", 0)
            prize_type = result.get("prizeType", "points")
            new_balance = data.get("newBalance", 0)
            next_spin = data.get("nextSpinAt")

            logger.spin_result(label, points, prize_type, self.acc)
            logger.info(f"Balance: {new_balance} pts | Next spin: {next_spin}", self.acc)
            return data
        else:
            logger.error(f"Spin failed: {data}", self.acc)
        return None

    def get_spin_history(self, page: int = 1, limit: int = 20) -> dict | None:
        return self.get(f"/api/spin/history?page={page}&limit={limit}")

    # ============ TASKS ============

    def get_tasks(self) -> list[dict]:
        """Get all available tasks"""
        data = self.get("/api/tasks")
        if not data:
            return []

        tasks = data.get("tasks", [])
        if tasks:
            logger.info(f"Loaded {len(tasks)} tasks", self.acc)
            for t in tasks:
                status = "✅" if t.get("isCompleted") else "⬜"
                logger.debug(
                    f"  {status} [{t.get('_id', '?')[:8]}] {t.get('title', '?')} "
                    f"({t.get('points', 0)} pts, {t.get('verificationType', '?')}, "
                    f"canStart={t.get('canStart')})",
                    self.acc,
                )
            return tasks

        return []

    def start_task(self, task_id: str, payload: dict | None = None) -> dict | None:
        """Start a task verification"""
        self._delay()
        kwargs = {}
        if payload:
            kwargs["json"] = payload
        data = self.post(f"/api/tasks/{task_id}/start", **kwargs)
        if data:
            logger.debug(f"Task start result: {data}", self.acc)
        return data

    def verify_task(self, task_id: str, payload: dict | None = None) -> dict | None:
        """Verify/complete a task"""
        self._delay()
        kwargs = {}
        if payload:
            kwargs["json"] = payload
        data = self.post(f"/api/tasks/{task_id}/verify", **kwargs)
        if data:
            logger.debug(f"Task verify result: {data}", self.acc)
        return data

    # ============ DREAMS ============

    def _get_dream_content(self) -> tuple[str | None, bytes | None]:
        """Get dream text (AI) and image (downloaded). Falls back to template text if AI fails."""
        import os
        from cooldown_manager import is_dream_on_cooldown, get_dream_cooldown_time_left
        from dream_generator import generate_dream_text, download_random_image

        if is_dream_on_cooldown(self.acc):
            left = get_dream_cooldown_time_left(self.acc)
            logger.warn(f"Dream on cooldown for {left}. Skipping generation.", self.acc)
            return None, None

        import os
        from pathlib import Path
        cache_dir = Path("data/dream_cache")
        cache_dir.mkdir(parents=True, exist_ok=True)
        
        # Sanitize account name for filesystem
        safe_acc = "".join(c for c in self.acc if c.isalnum() or c in ('-', '_')).strip()
        if not safe_acc:
            safe_acc = "unknown_acc"

        txt_path = cache_dir / f"{safe_acc}_text.txt"
        img_path = cache_dir / f"{safe_acc}_img.jpg"

        if txt_path.exists() and img_path.exists():
            logger.info("Using cached dream and image from previous failed upload attempt.", self.acc)
            try:
                with open(txt_path, "r", encoding="utf-8") as f:
                    text = f.read()
                with open(img_path, "rb") as f:
                    img = f.read()
                return text, img
            except Exception as e:
                logger.error(f"Failed to load dream cache, regenerating: {e}", self.acc)

        # Get AI text and matching image prompt
        ai_result = generate_dream_text(self.session, self.acc)
        
        if ai_result:
            text, image_prompt = ai_result
        else:
            # Fallback: simple random text
            starters = ["honestly my dream is", "what i really want:", "been thinking about",
                        "ngl i just want", "manifesting", "my biggest wish:"]
            middles = ["financial freedom for my family", "building something real in web3",
                       "making genuine connections in crypto", "traveling while stacking",
                       "proving that degens can change the world", "creating art on chain"]
            endings = ["wagmi", "lfg", "we're gonna make it", "trust the process", "🚀", "💜"]
            import random
            text = f"{random.choice(starters)} {random.choice(middles)}. {random.choice(endings)}"
            image_prompt = text
            logger.info("Using fallback text (AI unavailable)", self.acc)

        # Get image (pass the dedicated image prompt so it matches perfectly)
        img = download_random_image(self.session, self.acc, dream_text=image_prompt)
        if not img:
            # Generate minimal fallback PNG
            img = self._generate_minimal_png()
            logger.warn("Using generated fallback image", self.acc)

        # Save to cache so we don't regenerate if upload fails
        try:
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(text)
            with open(img_path, "wb") as f:
                f.write(img)
            logger.debug(f"Saved dream to cache: {txt_path.name}", self.acc)
        except Exception as e:
            logger.error(f"Failed to save dream cache: {e}", self.acc)

        return text, img

    @staticmethod
    def _generate_minimal_png(size: int = 400) -> bytes:
        """Generate a simple solid color PNG as absolute last resort"""
        r, g, b = random.randint(50, 200), random.randint(50, 200), random.randint(50, 200)
        raw_data = b""
        for _ in range(size):
            raw_data += b"\x00" + struct.pack("BBB", r, g, b) * size

        def _chunk(ct, d):
            c = ct + d
            return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

        png = b"\x89PNG\r\n\x1a\n"
        png += _chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        png += _chunk(b"IDAT", zlib.compress(raw_data, 6))
        png += _chunk(b"IEND", b"")
        return png

    def _clear_dream_cache(self):
        """Remove cached dream text and image for this account."""
        from pathlib import Path
        safe_acc = "".join(c for c in self.acc if c.isalnum() or c in ('-', '_')).strip()
        if not safe_acc:
            safe_acc = "unknown_acc"
        cache_dir = Path("data/dream_cache")
        txt_path = cache_dir / f"{safe_acc}_text.txt"
        img_path = cache_dir / f"{safe_acc}_img.jpg"
        try:
            if txt_path.exists(): txt_path.unlink()
            if img_path.exists(): img_path.unlink()
            logger.debug(f"Cleared dream cache for {safe_acc}", self.acc)
        except Exception as e:
            logger.error(f"Failed to clear cache: {e}", self.acc)

    def upload_dream(self, text: str, image_bytes: bytes) -> dict | None:
        """Upload a single dream with image using CurlMime (multipart/form-data). Retries on 429."""
        url = f"{API_BASE}/api/dreams"

        for attempt in range(5):
            headers = {**self.base_headers}
            
            # Disable `Expect: 100-continue` which causes curl (55/56) Connection Reset and Timeouts on proxies
            headers["Expect"] = ""

            try:
                from urllib3.filepost import encode_multipart_formdata
                import secrets
                
                logger.debug(f"→ POST /api/dreams (attempt {attempt+1}, text: {text[:30]}...)", self.acc)
                
                fields = {
                    "image": ("dream.jpg", image_bytes, "image/jpeg"),
                    "description": text
                }
                
                # Mimic Chrome's multipart boundary exact format to bypass Cloudflare WAF fingerprinting
                boundary = "----WebKitFormBoundary" + secrets.token_hex(8)
                body, content_type = encode_multipart_formdata(fields, boundary=boundary)
                
                headers["Content-Type"] = content_type
                headers["Content-Length"] = str(len(body))

                # CRITICAL: Use a FRESH proxy for each upload attempt!
                # The original session proxy may be dead after sitting idle during AI image generation.
                # Getting a new proxy on each retry dramatically increases success rate.
                import curl_cffi.requests
                from proxy_manager import ProxyManager
                fresh_proxy = ProxyManager().get()
                upload_proxies = {"http": fresh_proxy, "https": fresh_proxy} if fresh_proxy else None
                
                imp_target = get_impersonate_target(self.fp.get("chrome_version", 120))
                upload_session = curl_cffi.requests.Session(
                    impersonate=imp_target, 
                    proxies=upload_proxies
                )
                for k, v in self.session.cookies.get_dict().items():
                    upload_session.cookies.set(k, v)

                logger.debug(f"Upload attempt {attempt+1}/5 via proxy {fresh_proxy[:30] if fresh_proxy else 'direct'}...", self.acc)
                resp = upload_session.post(
                    url,
                    headers=headers,
                    data=body,
                    timeout=60,
                )
                logger.debug(f"← {resp.status_code} ({len(resp.content)} bytes)", self.acc)

                if resp.status_code in (200, 201):
                    data = resp.json()
                    logger.success("Dream uploaded! ✅", self.acc)
                    self._clear_dream_cache()
                    return data
                elif resp.status_code == 429:
                    error_text = resp.text
                    if "hours before uploading" in error_text.lower():
                        logger.error(f"Daily dream limit reached: {error_text[:100]}", self.acc)
                        
                        # Extract hours using regex and save cooldown
                        import re
                        match = re.search(r"wait\s+(\d+)\s+hours", error_text.lower())
                        wait_hours = int(match.group(1)) if match else 24
                        from cooldown_manager import set_dream_cooldown
                        set_dream_cooldown(self.acc, wait_hours)
                        
                        # Dream was already accepted → clean up stale cache
                        self._clear_dream_cache()
                        
                        # Return special flag so we can abort the whole task
                        return {"success": False, "daily_limit": True}

                    wait = 15 * (attempt + 1)
                    logger.warn(f"Rate limited (429): {error_text[:200]}, waiting {wait}s... (attempt {attempt+1}/3)", self.acc)
                    time.sleep(wait)
                    continue
                else:
                    logger.error(f"Dream upload: {resp.status_code} {resp.text[:200]}", self.acc)
                    return None
            except Exception as e:
                logger.error(f"Dream upload error: {e}", self.acc)
                if attempt < 4:
                    time.sleep(10)
                    continue
                return None

        return None

    def _get_my_dream_count(self) -> int:
        """Check how many dreams the user already uploaded"""
        data = self.get("/api/dreams/mine?page=1&limit=1")
        if data and data.get("success"):
            pagination = data.get("pagination", {})
            total = pagination.get("total", 0)
            logger.debug(f"Already uploaded {total} dreams", self.acc)
            return total
        return 0

    def upload_dreams_for_task(self, count: int = 3) -> int:
        """Upload dreams for the 'Submit Your Dream' task. Checks existing count first."""
        # Check how many we already have
        existing = self._get_my_dream_count()
        needed = max(0, count - existing)

        if needed == 0:
            logger.info(f"Already have {existing} dreams, no upload needed!", self.acc)
            return existing

        logger.info(f"📸 Need {needed} more dreams (have {existing}/{count}), uploading...", self.acc)
        uploaded = 0

        for i in range(needed):
            # Big delay between uploads to avoid 429
            if i > 0:
                wait = random.uniform(20, 35)
                logger.info(f"Waiting {wait:.0f}s before next dream upload...", self.acc)
                time.sleep(wait)

            text, img = self._get_dream_content()
            if not text or not img:
                logger.warn("Stopping dream uploads due to cooldown.", self.acc)
                break
                
            logger.info(f"Dream {i+1}/{needed}: {text[:50]}...", self.acc)

            result = self.upload_dream(text, img)
            if result and result.get("success", True) and not result.get("daily_limit"):
                uploaded += 1
                logger.info(f"Dream {existing + uploaded}/{count} uploaded ✅", self.acc)
            elif result and result.get("daily_limit"):
                logger.warn("Stopping dream uploads due to 24-hour daily limit.", self.acc)
                break
            else:
                logger.warn(f"Dream upload {i+1}/{needed} failed", self.acc)

        logger.info(f"Uploaded {uploaded}/{needed} new dreams (total: {existing + uploaded}/{count})", self.acc)
        return existing + uploaded

    # ============ ORGANIC ACTIVITY ============

    def get_explore_dreams(self, limit: int = 10) -> list:
        """Fetch recent dreams from the global feed to simulate reading"""
        try:
            resp = self.get(f"/api/dreams?limit={limit}")
            if not resp: return []
            
            if isinstance(resp, dict):
                # Standard pattern: return { dreams: [...] } or { data: [...] }
                return resp.get("dreams", resp.get("data", resp.get("items", [])))
            elif isinstance(resp, list):
                return resp
            return []
        except Exception as e:
            logger.debug(f"Failed to fetch explore dreams: {e}", self.acc)
            return []

    def upvote_dream(self, dream_id: str) -> bool:
        """Like a specific dream by ID"""
        try:
            url = f"{API_BASE}/api/dreams/{dream_id}/upvote"
            resp = self.session.post(url, timeout=self.timeout)
            if resp.status_code in [200, 201]:
                return True
            return False
        except Exception:
            return False

    # ============ REFERRALS ============

    def get_referral_stats(self) -> dict | None:
        return self.get("/api/referrals/stats")

    def get_referral_friends(self) -> dict | None:
        return self.get("/api/referrals/friends")
