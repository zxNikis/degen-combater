"""
Account loading and parsing

Format: LOGIN_TWITTER:PAS_TWITTER:CT0:TOKEN_TWITTER:2FA_SECRET:MAIL_TWITTER:PAS_MAIL_TWITTER:REFRESH_TOKEN:CLIENT_ID

Example (real):
Demn283272:rywe8870:18b5bcf4a3db08...bba2a:f5ec254...b30b74:2fa.fb.tools/6BOVHJMUL3CMJAQ2:e24768@hotmail.com:Kajiki9030zicesi:M.C552_BAY...:9e5f94bc-...
"""
import os
from dataclasses import dataclass

from config import ACCOUNTS_FILE, WALLETS_FILE
import logger


@dataclass
class Account:
    login: str            # Twitter username
    password: str         # Twitter password
    ct0: str              # Twitter ct0 CSRF token (cookie)
    auth_token: str       # Twitter auth_token (cookie)
    totp_secret: str      # 2FA TOTP secret (raw base32, prefix stripped)
    email: str            # Email address
    email_password: str   # Email password
    refresh_token: str    # Twitter refresh token
    client_id: str        # Twitter client ID (UUID)
    wallet_private_key: str = ""  # ETH wallet private key (from wallets.txt)

    @property
    def display_name(self) -> str:
        return self.login

    @property
    def has_twitter_cookies(self) -> bool:
        """Check if we have ct0 and auth_token to skip Twitter login"""
        return bool(self.ct0) and bool(self.auth_token)


def _parse_2fa(raw: str) -> str:
    """
    Strip 2FA provider prefix and return raw TOTP secret.
    Input:  '2fa.fb.tools/6BOVHJMUL3CMJAQ2'
    Output: '6BOVHJMUL3CMJAQ2'
    """
    if "/" in raw:
        return raw.split("/", 1)[-1].strip()
    return raw.strip()


def load_accounts() -> list[Account]:
    """Load accounts from file and pair with wallet keys"""
    accounts = []

    if not os.path.exists(ACCOUNTS_FILE):
        logger.error(f"Accounts file not found: {ACCOUNTS_FILE}")
        return accounts

    # Load wallet private keys
    wallets = []
    if os.path.exists(WALLETS_FILE):
        with open(WALLETS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    wallets.append(line)
        if wallets:
            logger.info(f"Loaded {len(wallets)} wallet keys")

    # Load accounts
    with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
        idx = 0
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("=") or line.startswith("↓") or line.startswith("💵") or line.startswith("⚠") or line.startswith("🚨"):
                continue

            # Skip known header/footer lines from shops
            if "Заказ:" in line or "Сайт недоступен" in line or "актуальный адрес" in line:
                continue
            if "Попробуй прокси" in line or "Внимание!" in line or "ВАЖНО!" in line:
                continue
            if "Ваш заказ" in line or "darkstore" in line or "nodemaven" in line or "belurk" in line:
                continue

            # Clean line of potential weird characters
            line = line.strip().strip("'").strip('"')

            # Replace | with : to standardize if it's the new format
            line_normalized = line.replace("|", ":").replace(";", ":")
            parts = [p.strip() for p in line_normalized.split(":")]
            
            # Use regex to extract ct0 and auth_token from ANYWHERE in the raw line
            import re
            auth_token_match = re.search(r'(?:auth_token(?:=|:))?([a-f0-9]{40})', line)
            auth_token = auth_token_match.group(1) if auth_token_match else ""
            
            ct0_match = re.search(r'(?:ct0(?:=|:))?([a-f0-9]{150,170})', line)
            ct0 = ct0_match.group(1) if ct0_match else ""

            if len(parts) < 3:
                logger.warn(f"Line {line_num}: unknown format (too few parts). Line: {line[:30]}...")
                continue
                
            login = parts[0]
            password = parts[1]
            totp_secret = ""
            email = ""
            email_password = ""
            
            # Find email and 2FA dynamically
            for p in parts[2:]:
                if "@" in p and "." in p and len(p) > 5:
                    email = p
                elif len(p) == 16 and p.isupper() and not totp_secret:
                    totp_secret = _parse_2fa(p)
                elif len(p) == 32 and p.isalnum() and not totp_secret: 
                    totp_secret = _parse_2fa(p)
                # Fallbacks for specific older formats
                
            # If we didn't find them dynamically but the list is long, assume positional fallback
            if len(parts) >= 7 and "firstmail" in parts[2] or "@" in parts[2]:
                email = parts[2]
                email_password = parts[3]
                if not totp_secret and len(parts[4]) == 16:
                    totp_secret = _parse_2fa(parts[4])

            # Legacy Format: LOGIN:PASS:CT0:TOKEN:2FA:MAIL:MAIL_PASS:REFRESH:CLIENT_ID
            if not email and len(parts) >= 6 and ("@" in parts[5]):
                email = parts[5]
                email_password = parts[6] if len(parts) > 6 else ""
                if not totp_secret:
                    totp_secret = _parse_2fa(parts[4])

            # If regex missed cookies, try to find them by length 
            if not auth_token:
                for p in parts:
                    if len(p) == 40 and p.isalnum() and not "@" in p:
                        auth_token = p
                        break
            if not ct0:
                for p in parts:
                    if len(p) > 130 and p.isalnum():
                        ct0 = p
                        break

            acc = Account(
                login=login,
                password=password,
                ct0=ct0,
                auth_token=auth_token,
                totp_secret=totp_secret,
                email=email,
                email_password=email_password,
                refresh_token="",
                client_id="",
            )

            # Assign wallet
            if idx < len(wallets):
                acc.wallet_private_key = wallets[idx]

            accounts.append(acc)
            logger.debug(
                f"#{idx+1} Loaded: {acc.display_name} | "
                f"cookies: {'✅' if acc.has_twitter_cookies else '❌'} | "
                f"2FA: {totp_secret[:8]}... | "
                f"email: {acc.email} | "
                f"wallet: {'✅' if acc.wallet_private_key else '❌'}"
            )
            idx += 1

    if accounts:
        logger.success(f"Loaded {len(accounts)} accounts")
    else:
        logger.error("No accounts loaded!")

    return accounts
