"""
Twitter OAuth2 flow automation for dream.degen.tips

Flow:
1. GET /api/oauth/x/login → 302 redirect to Twitter OAuth page (with state, code_challenge)
2. Login to Twitter via API (guest token → flow → auth)
3. Authorize the app on Twitter → get redirect URL with code
4. GET /api/oauth/x/login/callback?state=...&code=... → sets cookies, 302 to main site
"""
import re
import time
import json
import random
import hashlib
import base64
import os
import secrets

from urllib.parse import urlparse, parse_qs, urlencode, quote
from curl_cffi.requests import Session
import pyotp

from config import API_BASE, TWITTER_BEARER_TOKEN, TWITTER_CLIENT_ID, TWITTER_OAUTH_REDIRECT
from fingerprint import generate_fingerprint, get_navigation_headers
import logger


class TwitterAuth:
    def __init__(self, session: Session, fingerprint: dict, account_name: str = ""):
        self.session = session
        self.fp = fingerprint
        self.acc = account_name

    def get_oauth_url(self, ref_code: str = "") -> tuple[str, str] | None:
        """
        Step 1: Hit /api/oauth/x/login?ref=XXX to get Twitter OAuth URL
        Returns (twitter_oauth_url, state) or None on failure
        """
        logger.info("Getting OAuth URL from degen API...", self.acc)

        headers = get_navigation_headers(self.fp)
        headers["referer"] = "https://dream.degen.tips/"
        headers["sec-fetch-site"] = "same-site"

        # Build URL with ref parameter (critical for referral tracking!)
        oauth_login_url = f"{API_BASE}/api/oauth/x/login"
        if ref_code:
            oauth_login_url += f"?ref={ref_code}"
        
        logger.debug(f"→ GET {oauth_login_url}", self.acc)

        resp = self.session.get(
            oauth_login_url,
            headers=headers,
            allow_redirects=False,
        )

        logger.debug(f"← Status: {resp.status_code}", self.acc)
        logger.debug(f"← Headers: {dict(resp.headers)}", self.acc)

        if resp.status_code != 302:
            logger.error(f"Expected 302, got {resp.status_code}", self.acc)
            logger.debug(f"← Body: {resp.text[:500]}", self.acc)
            return None

        location = resp.headers.get("location", "")
        logger.debug(f"← Location: {location[:150]}...", self.acc)

        if "twitter.com" not in location and "x.com" not in location:
            logger.error(f"Unexpected redirect: {location[:100]}", self.acc)
            return None

        # Extract state from URL
        parsed = urlparse(location)
        params = parse_qs(parsed.query)
        state = params.get("state", [""])[0]

        logger.success(f"Got OAuth URL (state: {state[:16]}...)", self.acc)
        return location, state

    def _prepare_twitter_session(self, oauth_url: str):
        """
        Visit the Twitter OAuth page to set essential browser cookies (att, ct0, guest_id, etc.)
        A real browser always visits the page first before making API calls.
        Without these cookies, Twitter detects automated login → error 399.
        """
        logger.info("Visiting Twitter OAuth page for cookies...", self.acc)

        headers = {
            "user-agent": self.fp["user_agent"],
            "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "accept-language": "en-US,en;q=0.5",
            "accept-encoding": "gzip, deflate, br",
            "sec-ch-ua": self.fp["sec_ch_ua"],
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": self.fp["sec_ch_ua_platform"],
            "sec-fetch-dest": "document",
            "sec-fetch-mode": "navigate",
            "sec-fetch-site": "cross-site",
            "sec-fetch-user": "?1",
            "upgrade-insecure-requests": "1",
        }

        try:
            resp = self.session.get(oauth_url, headers=headers, allow_redirects=True, timeout=10)
            logger.debug(f"Twitter OAuth page: {resp.status_code} ({len(resp.text)} bytes)", self.acc)
            logger.debug(f"Cookies set: {list(self.session.cookies.get_dict().keys())}", self.acc)
        except Exception as e:
            logger.debug(f"OAuth page visit failed (non-critical): {e}", self.acc)

    def _generate_js_instrumentation(self) -> str:
        """
        Generate a realistic-looking JS instrumentation response.
        Twitter checks this to verify the login comes from a real browser.
        An empty '{}' response triggers error 399 (anti-bot).
        """
        # Generate fingerprint hash (mimics real browser's canvas/webgl fingerprint hash)
        fp_key = secrets.token_hex(32)  # 64-char hex like real browser fingerprint
        fp_value = secrets.token_hex(8)  # 16-char hex
        timestamp = str(int(time.time() * 1000))

        return json.dumps({
            "rf": {
                fp_key: {
                    "r": fp_value,
                    "t": timestamp,
                }
            },
            "s": "https://abs.twimg.com/responsive-web/client-web/main.c4e8e782.js",
        })

    def twitter_login(self, username: str, password: str, totp_secret: str) -> bool:
        """
        Step 2: Login to Twitter and get auth cookies (ct0 + auth_token)
        """
        logger.info("Logging into Twitter...", self.acc)

        # Get guest token
        headers = {
            "authorization": f"Bearer {TWITTER_BEARER_TOKEN}",
            "content-type": "application/json",
            "user-agent": self.fp["user_agent"],
            "x-twitter-active-user": "yes",
            "x-twitter-client-language": "en",
        }

        resp = self.session.post(
            "https://api.twitter.com/1.1/guest/activate.json",
            headers=headers,
            data="",
        )

        if resp.status_code != 200:
            logger.error(f"Failed to get guest token: {resp.status_code} {resp.text[:300]}", self.acc)
            return False

        guest_token = resp.json().get("guest_token")
        if not guest_token:
            logger.error(f"No guest token in response: {resp.text[:300]}", self.acc)
            return False

        logger.debug(f"Got guest token: {guest_token[:10]}...", self.acc)
        headers["x-guest-token"] = guest_token

        # Start login flow
        logger.debug("Starting login flow...", self.acc)
        flow_data = {
            "input_flow_data": {
                "flow_context": {
                    "debug_overrides": {},
                    "start_location": {"location": "manual_link"},
                }
            },
            "subtask_versions": {
                "action_list": 2, "alert_dialog": 1, "app_download_cta": 1,
                "check_logged_in_account": 1, "choice_selection": 3,
                "contacts_live_sync_permission_prompt": 0, "cta": 7,
                "email_verification": 2, "end_flow": 1, "enter_date": 1,
                "enter_email": 2, "enter_password": 5, "enter_phone": 2,
                "enter_recaptcha": 1, "enter_text": 5, "enter_username": 2,
                "generic_urt": 3, "in_app_notification": 1, "interest_picker": 3,
                "js_instrumentation": 1, "menu_dialog": 1,
                "notifications_permission_prompt": 2, "open_account": 2,
                "open_home_timeline": 1, "open_link": 1, "phone_verification": 4,
                "privacy_options": 1, "security_key": 3, "select_avatar": 4,
                "select_banner": 2, "settings_list": 7, "show_code": 1,
                "sign_up": 2, "sign_up_review": 4, "tweet_selection_urt": 1,
                "update_users": 1, "upload_media": 1, "user_recommendations_list": 4,
                "user_recommendations_urt": 1, "wait_spinner": 3, "web_modal": 1,
            },
        }

        resp = self.session.post(
            "https://api.twitter.com/1.1/onboarding/task.json?flow_name=login",
            headers=headers,
            json=flow_data,
        )

        if resp.status_code != 200:
            logger.error(f"Failed to start login flow: {resp.status_code} {resp.text[:500]}", self.acc)
            return False

        flow = resp.json()
        flow_token = flow.get("flow_token")
        subtasks = flow.get("subtasks", [])
        subtask_ids = [s["subtask_id"] for s in subtasks]
        logger.debug(f"Flow started, subtasks: {subtask_ids}", self.acc)

        # Keep x-guest-token in headers during the entire login flow
        ct0 = self._extract_ct0()
        if ct0:
            headers["x-csrf-token"] = ct0
            logger.debug(f"ct0 token: {ct0[:20]}...", self.acc)
        else:
            logger.debug("No ct0 cookie after flow start, relying on x-guest-token for auth", self.acc)

        # JS instrumentation subtask — send realistic browser fingerprint
        if "LoginJsInstrumentationSubtask" in subtask_ids:
            js_response = self._generate_js_instrumentation()
            resp = self.session.post(
                "https://api.twitter.com/1.1/onboarding/task.json",
                headers=headers,
                json={
                    "flow_token": flow_token,
                    "subtask_inputs": [{
                        "subtask_id": "LoginJsInstrumentationSubtask",
                        "js_instrumentation": {
                            "response": js_response,
                            "link": "next_link",
                        },
                    }],
                },
            )
            if resp.status_code == 200:
                flow = resp.json()
                flow_token = flow.get("flow_token")
                subtask_ids = [s["subtask_id"] for s in flow.get("subtasks", [])]
                logger.debug(f"After JS instrumentation, subtasks: {subtask_ids}", self.acc)
                ct0 = self._extract_ct0()
                if ct0:
                    headers["x-csrf-token"] = ct0
            else:
                logger.warn(f"JS instrumentation failed: {resp.status_code}", self.acc)

        # Human-like delay before entering username
        time.sleep(random.uniform(1.0, 2.0))

        # Enter username
        logger.info(f"Entering username: {username}", self.acc)
        
        # Determine the correct subtask format
        if "LoginEnterUserIdentifierSSO" in subtask_ids:
            username_subtask = {
                "subtask_id": "LoginEnterUserIdentifierSSO",
                "settings_list": {
                    "setting_responses": [{
                        "key": "user_identifier",
                        "response_data": {"text_data": {"result": username}},
                    }],
                    "link": "next_link",
                },
            }
        elif "LoginEnterUserIdentifier" in subtask_ids:
            # Alternative subtask format (some Twitter versions)
            username_subtask = {
                "subtask_id": "LoginEnterUserIdentifier",
                "enter_text": {
                    "text": username,
                    "link": "next_link",
                },
            }
        else:
            # Fallback: use SSO format and hope for the best
            logger.warn(f"Expected username subtask not found! Available: {subtask_ids}", self.acc)
            username_subtask = {
                "subtask_id": "LoginEnterUserIdentifierSSO",
                "settings_list": {
                    "setting_responses": [{
                        "key": "user_identifier",
                        "response_data": {"text_data": {"result": username}},
                    }],
                    "link": "next_link",
                },
            }
        
        resp = self.session.post(
            "https://api.twitter.com/1.1/onboarding/task.json",
            headers=headers,
            json={
                "flow_token": flow_token,
                "subtask_inputs": [username_subtask],
            },
        )

        if resp.status_code != 200:
            logger.error(f"Failed to enter username: {resp.status_code} | {resp.text[:200]}", self.acc)
            return False

        flow = resp.json()
        flow_token = flow.get("flow_token")
        subtasks = flow.get("subtasks", [])
        subtask_ids = [s["subtask_id"] for s in subtasks]
        logger.debug(f"After username, subtasks: {subtask_ids}", self.acc)
        ct0 = self._extract_ct0()
        if ct0:
            headers["x-csrf-token"] = ct0

        # Handle alternate identifier challenge (suspicious login)
        if "LoginEnterAlternateIdentifierSubtask" in subtask_ids:
            logger.warn("Twitter asks for alternate identifier (phone/email)", self.acc)
            resp = self.session.post(
                "https://api.twitter.com/1.1/onboarding/task.json",
                headers=headers,
                json={
                    "flow_token": flow_token,
                    "subtask_inputs": [{
                        "subtask_id": "LoginEnterAlternateIdentifierSubtask",
                        "enter_text": {
                            "text": username,
                            "link": "next_link",
                        },
                    }],
                },
            )
            if resp.status_code == 200:
                flow = resp.json()
                flow_token = flow.get("flow_token")
                subtask_ids = [s["subtask_id"] for s in flow.get("subtasks", [])]
                logger.debug(f"After alt identifier, subtasks: {subtask_ids}", self.acc)
                ct0 = self._extract_ct0()
                if ct0:
                    headers["x-csrf-token"] = ct0
            else:
                logger.error(f"Alt identifier failed: {resp.status_code} {resp.text[:300]}", self.acc)

        # Enter password (with human-like delay)
        time.sleep(random.uniform(1.0, 2.5))
        logger.info("Entering password...", self.acc)
        resp = self.session.post(
            "https://api.twitter.com/1.1/onboarding/task.json",
            headers=headers,
            json={
                "flow_token": flow_token,
                "subtask_inputs": [{
                    "subtask_id": "LoginEnterPassword",
                    "enter_password": {
                        "password": password,
                        "link": "next_link",
                    },
                }],
            },
        )

        if resp.status_code != 200:
            logger.error(f"Failed to enter password: {resp.status_code}", self.acc)
            logger.debug(f"Response: {resp.text[:500]}", self.acc)
            return False

        flow = resp.json()
        flow_token = flow.get("flow_token")
        subtasks = flow.get("subtasks", [])
        subtask_ids = [s["subtask_id"] for s in subtasks]
        logger.debug(f"After password, subtasks: {subtask_ids}", self.acc)
        ct0 = self._extract_ct0()
        if ct0:
            headers["x-csrf-token"] = ct0

        # Handle DuplicationCheck
        if "AccountDuplicationCheck" in subtask_ids:
            logger.debug("Handling account duplication check...", self.acc)
            resp = self.session.post(
                "https://api.twitter.com/1.1/onboarding/task.json",
                headers=headers,
                json={
                    "flow_token": flow_token,
                    "subtask_inputs": [{
                        "subtask_id": "AccountDuplicationCheck",
                        "check_logged_in_account": {
                            "link": "AccountDuplicationCheck_false",
                        },
                    }],
                },
            )
            if resp.status_code == 200:
                flow = resp.json()
                flow_token = flow.get("flow_token")
                subtasks = flow.get("subtasks", [])
                subtask_ids = [s["subtask_id"] for s in subtasks]
                logger.debug(f"After duplication check, subtasks: {subtask_ids}", self.acc)
                ct0 = self._extract_ct0()
                if ct0:
                    headers["x-csrf-token"] = ct0

        # Handle 2FA
        if "LoginTwoFactorAuthChallenge" in subtask_ids:
            logger.info("2FA required, generating TOTP code...", self.acc)
            if not totp_secret:
                logger.error("2FA required but no TOTP secret provided!", self.acc)
                return False

            try:
                totp = pyotp.TOTP(totp_secret)
                code = totp.now()
                logger.debug(f"Generated 2FA code: {code}", self.acc)
            except Exception as e:
                logger.error(f"Failed to generate TOTP: {e}", self.acc)
                return False

            resp = self.session.post(
                "https://api.twitter.com/1.1/onboarding/task.json",
                headers=headers,
                json={
                    "flow_token": flow_token,
                    "subtask_inputs": [{
                        "subtask_id": "LoginTwoFactorAuthChallenge",
                        "enter_text": {
                            "text": code,
                            "link": "next_link",
                        },
                    }],
                },
            )

            if resp.status_code != 200:
                logger.error(f"2FA verification failed: {resp.status_code} {resp.text[:300]}", self.acc)
                return False

            flow = resp.json()
            flow_token = flow.get("flow_token")
            subtasks = flow.get("subtasks", [])
            subtask_ids = [s["subtask_id"] for s in subtasks]
            logger.debug(f"After 2FA, subtasks: {subtask_ids}", self.acc)
            ct0 = self._extract_ct0()
            if ct0:
                headers["x-csrf-token"] = ct0

        # Check if login succeeded
        if "LoginSuccessSubtask" in subtask_ids or "SuccessExit" in subtask_ids:
            logger.success("Twitter login successful! ✅", self.acc)
            self._log_cookies("After Twitter login")
            return True

        # Check for errors
        for st in subtasks:
            sid = st.get("subtask_id", "")
            if "error" in sid.lower() or "denied" in sid.lower():
                logger.error(f"Login failed at subtask: {sid}", self.acc)
                return False

        logger.warn(f"Login flow ended with subtasks: {subtask_ids}", self.acc)
        # Verify by checking credentials
        is_logged = self._verify_twitter_login(headers)
        if is_logged:
            logger.success("Twitter login verified via API! ✅", self.acc)
        else:
            logger.error("Twitter login verification failed ❌", self.acc)
        return is_logged

    def authorize_app(self, oauth_url: str) -> str | None:
        """
        Step 3: Authorize the dream.degen.tips app on Twitter
        Returns the full callback redirect URL or None
        """
        logger.info("Authorizing dream.degen.tips app on Twitter...", self.acc)

        parsed = urlparse(oauth_url)
        params = parse_qs(parsed.query)

        ct0 = self._extract_ct0()
        if not ct0:
            logger.error("No ct0 token found, Twitter login may have failed", self.acc)
            self._log_cookies("Missing ct0")
            return None

        headers = {
            "authorization": f"Bearer {TWITTER_BEARER_TOKEN}",
            "user-agent": self.fp["user_agent"],
            "x-csrf-token": ct0,
            "x-twitter-active-user": "yes",
            "x-twitter-auth-type": "OAuth2Session",
            "x-twitter-client-language": "en",
            "referer": oauth_url,
            "sec-ch-ua": self.fp["sec_ch_ua"],
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": self.fp["sec_ch_ua_platform"],
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
            "accept": "*/*",
        }

        # GET the authorize endpoint to get the auth_code
        client_id = params.get("client_id", [TWITTER_CLIENT_ID])[0]
        code_challenge = params.get("code_challenge", [""])[0]
        code_challenge_method = params.get("code_challenge_method", ["S256"])[0]
        redirect_uri = params.get("redirect_uri", [""])[0]
        scope = params.get("scope", [""])[0]
        state = params.get("state", [""])[0]

        api_url = (
            f"https://twitter.com/i/api/2/oauth2/authorize?"
            f"client_id={client_id}"
            f"&code_challenge={code_challenge}"
            f"&code_challenge_method={code_challenge_method}"
            f"&redirect_uri={quote(redirect_uri, safe='')}"
            f"&response_type=code"
            f"&scope={quote(scope, safe='')}"
            f"&state={state}"
        )

        logger.debug(f"→ GET {api_url[:120]}...", self.acc)
        resp = self.session.get(api_url, headers=headers)
        logger.debug(f"← Status: {resp.status_code}", self.acc)

        if resp.status_code != 200:
            logger.error(f"Failed to get auth metadata: {resp.status_code}", self.acc)
            logger.debug(f"Response: {resp.text[:500]}", self.acc)
            return None

        auth_data = resp.json()
        auth_code = auth_data.get("auth_code")
        logger.debug(f"Auth code: {auth_code}", self.acc)

        if not auth_code:
            logger.error(f"No auth_code in response: {auth_data}", self.acc)
            return None

        # POST to approve the authorization
        ct0 = self._extract_ct0()
        if ct0:
            headers["x-csrf-token"] = ct0
        headers["content-type"] = "application/x-www-form-urlencoded"

        approve_data = urlencode({
            "approval": "true",
            "code": auth_code,
        })

        logger.debug(f"→ POST approve with code={auth_code[:20]}...", self.acc)
        resp = self.session.post(
            "https://twitter.com/i/api/2/oauth2/authorize",
            headers=headers,
            data=approve_data,
        )

        logger.debug(f"← Status: {resp.status_code}", self.acc)

        if resp.status_code != 200:
            logger.error(f"Failed to approve OAuth: {resp.status_code}", self.acc)
            logger.debug(f"Response: {resp.text[:500]}", self.acc)
            return None

        result = resp.json()
        redirect_url = result.get("redirect_uri", "")
        logger.debug(f"Redirect URL: {redirect_url[:120]}...", self.acc)

        if not redirect_url:
            logger.error(f"No redirect_uri in approval response: {result}", self.acc)
            return None

        # Extract the code from redirect URL
        parsed_redirect = urlparse(redirect_url)
        code_params = parse_qs(parsed_redirect.query)
        code = code_params.get("code", [None])[0]

        if code:
            logger.success(f"Got authorization code: {code[:20]}...", self.acc)
        else:
            logger.error(f"No code in redirect URL: {redirect_url}", self.acc)

        return redirect_url

    def complete_oauth_callback(self, callback_url: str) -> bool:
        """
        Step 4: Complete OAuth by calling the callback URL
        This should set the degen session cookies
        """
        logger.info("Completing OAuth callback...", self.acc)

        headers = get_navigation_headers(self.fp)
        headers["referer"] = "https://twitter.com/"

        logger.debug(f"→ GET {callback_url[:100]}...", self.acc)

        resp = self.session.get(
            callback_url,
            headers=headers,
            allow_redirects=False,
        )

        logger.debug(f"← Status: {resp.status_code}", self.acc)
        logger.debug(f"← Headers: location={resp.headers.get('location', 'none')}", self.acc)
        self._log_cookies("After callback")

        if resp.status_code == 302:
            location = resp.headers.get("location", "")
            logger.success(f"OAuth callback OK → {location[:80]}", self.acc)

            # Follow redirect to dream.degen.tips to set all cookies  
            if "dream.degen.tips" in location:
                logger.debug(f"Following redirect to {location[:80]}...", self.acc)
                resp2 = self.session.get(location, headers=headers)
                logger.debug(f"Main page status: {resp2.status_code}", self.acc)
                self._log_cookies("After main page redirect")
            return True
        elif resp.status_code == 200:
            logger.success("OAuth callback returned 200", self.acc)
            self._log_cookies("After callback 200")
            return True
        else:
            logger.error(f"OAuth callback failed: {resp.status_code}", self.acc)
            logger.debug(f"Response: {resp.text[:500]}", self.acc)
            return False

    def _extract_ct0(self) -> str | None:
        """Extract ct0 CSRF token from session cookies"""
        # curl_cffi cookies can be accessed by name directly
        try:
            val = self.session.cookies.get("ct0")
            if val:
                return val
        except Exception:
            pass
        # Fallback: iterate
        try:
            jar = self.session.cookies.jar if hasattr(self.session.cookies, 'jar') else self.session.cookies
            for cookie in jar:
                name = cookie.name if hasattr(cookie, 'name') else str(cookie)
                if name == "ct0":
                    return cookie.value if hasattr(cookie, 'value') else self.session.cookies.get("ct0")
        except Exception:
            pass
        return None

    def _log_cookies(self, context: str = ""):
        """Log all current cookies for debugging"""
        try:
            # Use dict representation
            cookie_dict = self.session.cookies.get_dict()
            logger.debug(f"Cookies [{context}]: {len(cookie_dict)} total", self.acc)
            for name, val in cookie_dict.items():
                display_val = val[:30] + "..." if len(str(val)) > 30 else val
                logger.debug(f"  🍪 {name} = {display_val}", self.acc)
        except Exception as e:
            logger.debug(f"Cookies [{context}]: error reading: {e}", self.acc)

    def _verify_twitter_login(self, headers: dict) -> bool:
        """Verify if we're actually logged into Twitter"""
        ct0 = self._extract_ct0()
        if not ct0:
            logger.debug("No ct0 for verification", self.acc)
            return False
        headers["x-csrf-token"] = ct0
        try:
            resp = self.session.get(
                "https://api.twitter.com/1.1/account/verify_credentials.json",
                headers=headers,
            )
            logger.debug(f"Verify credentials: {resp.status_code}", self.acc)
            return resp.status_code == 200
        except Exception as e:
            logger.debug(f"Verify credentials error: {e}", self.acc)
            return False


def do_full_twitter_auth(
    session: Session,
    fingerprint: dict,
    username: str,
    password: str,
    totp_secret: str,
    account_name: str = "",
    ct0: str = "",
    auth_token: str = "",
    ref_code: str = "",
) -> bool:
    """
    Full Twitter OAuth flow for dream.degen.tips
    Returns True if successful (session will have the necessary cookies)
    
    If ct0 and auth_token are provided, skips login flow (fast path).
    ref_code is passed to OAuth login URL for referral tracking.
    """
    auth = TwitterAuth(session, fingerprint, account_name)

    # Step 1: Get OAuth URL (with ref code for referral tracking)
    result = auth.get_oauth_url(ref_code=ref_code)
    if not result:
        return False
    oauth_url, state = result

    time.sleep(1)

    # FAST PATH: If we have ct0 + auth_token, skip login and go straight to authorize
    if ct0 and auth_token:
        logger.info("🚀 Fast path: using pre-existing Twitter cookies (ct0 + auth_token)", account_name)
        session.cookies.set("ct0", ct0, domain=".twitter.com")
        session.cookies.set("auth_token", auth_token, domain=".twitter.com")
        # Also set for x.com
        session.cookies.set("ct0", ct0, domain=".x.com")
        session.cookies.set("auth_token", auth_token, domain=".x.com")
        logger.debug(f"Set ct0={ct0[:20]}... auth_token={auth_token[:20]}...", account_name)

        # Verify the cookies work
        logger.debug("Verifying Twitter cookies...", account_name)
        test_headers = {
            "authorization": f"Bearer {TWITTER_BEARER_TOKEN}",
            "x-csrf-token": ct0,
            "x-twitter-auth-type": "OAuth2Session",
            "x-twitter-active-user": "yes",
            "user-agent": fingerprint["user_agent"],
        }
        try:
            verify_resp = session.get(
                "https://api.twitter.com/1.1/account/verify_credentials.json",
                headers=test_headers,
            )
            if verify_resp.status_code == 200:
                logger.success("Twitter cookies are valid! ✅", account_name)
            else:
                logger.warn(f"Twitter cookies check returned {verify_resp.status_code}, trying anyway...", account_name)
        except Exception as e:
            logger.warn(f"Cookie verification error: {e}, trying anyway...", account_name)

    else:
        # SLOW PATH: Full login flow
        logger.info("Using full Twitter login flow (no pre-existing cookies)", account_name)

        # Visit Twitter OAuth page first to set browser cookies (att, ct0, etc.)
        # This is critical — without it, Twitter returns error 399 (anti-bot)
        auth._prepare_twitter_session(oauth_url)
        time.sleep(random.uniform(1.0, 2.0))

        # Step 2: Login to Twitter
        if not auth.twitter_login(username, password, totp_secret):
            return False

    time.sleep(1)

    # Step 3: Authorize the app
    callback_url = auth.authorize_app(oauth_url)
    
    # FALLBACK: If fast path failed (dead cookies), retry with full login
    if not callback_url and ct0 and auth_token and password:
        logger.warn("Fast path cookies failed! Falling back to full login (username + password + 2FA)...", account_name)
        
        # Clear ALL dead cookies to start completely fresh
        try:
            session.cookies.clear()
            logger.debug("Cleared all session cookies for clean login", account_name)
        except Exception as e:
            logger.debug(f"Cookie clear error: {e}", account_name)
        
        # Create fresh auth object to avoid any stale state
        auth = TwitterAuth(session, fingerprint, account_name)
        
        # Re-get OAuth URL (old one may be expired)
        result2 = auth.get_oauth_url(ref_code=ref_code)
        if not result2:
            logger.error("Failed to get new OAuth URL for fallback login", account_name)
            return False
        oauth_url, state = result2
        
        time.sleep(1)
        
        # Visit Twitter OAuth page first to set browser cookies (att, ct0, etc.)
        auth._prepare_twitter_session(oauth_url)
        time.sleep(random.uniform(1.0, 2.0))
        
        # Full login flow: username → password → 2FA
        if not auth.twitter_login(username, password, totp_secret):
            logger.error("Full login fallback also failed ❌", account_name)
            return False
        
        time.sleep(1)
        
        # Try authorize again with fresh login session
        callback_url = auth.authorize_app(oauth_url)
        if not callback_url:
            logger.error("Authorization failed even after full login ❌", account_name)
            return False
    elif not callback_url:
        return False

    time.sleep(1)

    # Step 4: Complete OAuth callback
    return auth.complete_oauth_callback(callback_url)
