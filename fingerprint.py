import random


# Chrome versions that curl_cffi can impersonate (TLS fingerprint must match User-Agent)
# Verified against curl_cffi's impersonate.py — only these actually work:
#   chrome100, 101, 104, 107, 110, 116, 119, 120, 123, 124, 131, 133a, 136, 142
# We use newer versions for realism; the User-Agent number matches.
CHROME_VERSIONS = [120, 123, 124, 131, 136, 142]

# Some versions have non-obvious impersonate target names in curl_cffi
# Map: chrome_version_number -> curl_cffi impersonate string
# If a version isn't here, the default "chrome{ver}" is used
IMPERSONATE_OVERRIDES = {
    # 133 is "chrome133a" in curl_cffi, NOT "chrome133"
    # We don't use 133 in CHROME_VERSIONS, but keep this for safety
    133: "chrome133a",
}


def get_impersonate_target(chrome_ver: int) -> str:
    """Get the correct curl_cffi impersonate target string for a Chrome version."""
    return IMPERSONATE_OVERRIDES.get(chrome_ver, f"chrome{chrome_ver}")

# OS variants
OS_VARIANTS = [
    ("Windows NT 10.0; Win64; x64", "Windows"),
    ("Windows NT 11.0; Win64; x64", "Windows"),
    ("Macintosh; Intel Mac OS X 10_15_7", "macOS"),
    ("Macintosh; Intel Mac OS X 13_5_1", "macOS"),
    ("X11; Linux x86_64", "Linux"),
]

SCREEN_RESOLUTIONS = [
    (1920, 1080), (2560, 1440), (1366, 768),
    (1536, 864), (1440, 900), (1680, 1050),
    (3840, 2160), (2560, 1080),
]

LANGUAGES = [
    "en-US,en;q=0.9",
    "en-US,en;q=0.9,ru;q=0.8",
    "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "en-GB,en;q=0.9",
]


def generate_fingerprint() -> dict:
    """Generate a random browser fingerprint"""
    chrome_ver = random.choice(CHROME_VERSIONS)
    os_string, platform = random.choice(OS_VARIANTS)
    screen = random.choice(SCREEN_RESOLUTIONS)
    lang = random.choice(LANGUAGES)

    user_agent = (
        f"Mozilla/5.0 ({os_string}) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{chrome_ver}.0.0.0 Safari/537.36"
    )

    sec_ch_ua = (
        f'"Not:A-Brand";v="99", "Google Chrome";v="{chrome_ver}", '
        f'"Chromium";v="{chrome_ver}"'
    )

    return {
        "user_agent": user_agent,
        "sec_ch_ua": sec_ch_ua,
        "sec_ch_ua_mobile": "?0",
        "sec_ch_ua_platform": f'"{platform}"',
        "accept_language": lang,
        "screen_width": screen[0],
        "screen_height": screen[1],
        "platform": platform,
        "chrome_version": chrome_ver,
    }


def get_browser_headers(fp: dict) -> dict:
    """Get standard browser headers from fingerprint for API requests"""
    return {
        "accept": "application/json, text/plain, */*",
        "accept-encoding": "gzip, deflate, br, zstd",
        "accept-language": fp["accept_language"],
        "origin": "https://dream.degen.tips",
        "referer": "https://dream.degen.tips/",
        "sec-ch-ua": fp["sec_ch_ua"],
        "sec-ch-ua-mobile": fp["sec_ch_ua_mobile"],
        "sec-ch-ua-platform": fp["sec_ch_ua_platform"],
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-site",
        "user-agent": fp["user_agent"],
    }


def get_navigation_headers(fp: dict) -> dict:
    """Get headers for page navigation requests"""
    return {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "accept-encoding": "gzip, deflate, br, zstd",
        "accept-language": fp["accept_language"],
        "sec-ch-ua": fp["sec_ch_ua"],
        "sec-ch-ua-mobile": fp["sec_ch_ua_mobile"],
        "sec-ch-ua-platform": fp["sec_ch_ua_platform"],
        "sec-fetch-dest": "document",
        "sec-fetch-mode": "navigate",
        "sec-fetch-site": "cross-site",
        "sec-fetch-user": "?1",
        "upgrade-insecure-requests": "1",
        "user-agent": fp["user_agent"],
    }
