import os

# === Paths ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.txt")
PROXIES_FILE = os.path.join(DATA_DIR, "proxies.txt")
WALLETS_FILE = os.path.join(DATA_DIR, "wallets.txt")

# Create directories
os.makedirs(SESSIONS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

# === API ===
API_BASE = "https://api.dream.degen.tips"
SITE_BASE = "https://dream.degen.tips"
REFERRAL_CODE = "zxNikis"
REFERRAL_LINK = f"{SITE_BASE}/login?ref={REFERRAL_CODE}"

# === AI Integration (OpenRouter) ===
USE_OPENROUTER_AI = True
OPENROUTER_API_KEY = ""

# Text generation model (Logic and Prompts)
OPENROUTER_MODEL = "openai/gpt-4o-mini" 

# Image generation model via /chat/completions with modalities
# google/gemini-2.5-flash-image uses $30/M tokens, whereas openai/gpt-5-image-mini uses $8/M tokens.
USE_OPENROUTER_IMAGE = True 
OPENROUTER_IMAGE_MODEL = "openai/gpt-5-image-mini"

# Pexels API Key for free high-quality stock images (Optional fallback or primary source)
PEXELS_API_KEY = ""




# === Twitter OAuth2 ===
TWITTER_CLIENT_ID = "QVotTnk2ZUZfT09PTzFLVW1jVmw6MTpjaQ"
TWITTER_OAUTH_REDIRECT = f"{API_BASE}/api/oauth/x/login/callback"
TWITTER_OAUTH_SCOPES = "tweet.read users.read follows.read like.read offline.access"
TWITTER_BEARER_TOKEN = "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"

# === Timing ===
SPIN_COOLDOWN_HOURS = 24
TASK_VERIFY_DELAY = 12  # seconds to wait between start and verify
REQUEST_DELAY = (1, 3)  # random delay between requests (min, max) seconds
RETRY_DELAY = 5  # seconds to wait before retry on 429
MAX_RETRIES = 3
