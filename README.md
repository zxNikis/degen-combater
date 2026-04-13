# 🎩 DegenCombater

A high-performance, multi-threaded API farming bot designed for the `dream.degen.tips` platform. 

Unlike heavy Selenium/Playwright scripts, this tool operates entirely via direct API requests. It uses `curl_cffi` for advanced TLS fingerprinting to bypass WAFs and bot protection without the overhead of running a full browser.

## ⚡ Core Features

* **Advanced Anti-Bot Evasion:** Uses custom browser fingerprinting (`Chrome 120-142` impersonation) and TLS spoofing via `curl_cffi`.
* **Smart Authentication:** Full Twitter OAuth2 flow with automatic 2FA TOTP resolution and session cookie caching.
* **AI Content Generation:** Integrates with OpenRouter (GPT-4o-mini / Gemini / GPT-5-image) to automatically generate unique "Dreams" (text + matching image) and fallback logic (Pexels, Lexica, Pollinations).
* **Organic Activity Simulation:** Randomly parses the global feed and upvotes other users' posts to build account trust.
* **Fully Automated Flow:** Handles wallet connection, onboarding, daily wheel spins, and task completion in parallel.
* **Multi-threading:** Process dozens of accounts simultaneously with strict proxy binding.

## 🛠 Tech Stack
* **Python 3.10+**
* `curl_cffi` (For HTTP/2 and TLS impersonation)
* `eth_account` (For wallet derivation)
* `concurrent.futures` (For multithreading)

## 🚀 Setup & Usage

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt