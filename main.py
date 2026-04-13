"""
DegenCombater — Multi-threaded farming tool for dream.degen.tips
"""
import sys
import time
import random
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi.requests import Session

import logger
from config import REFERRAL_LINK, API_BASE, SITE_BASE, REFERRAL_CODE
from accounts import Account, load_accounts
from proxy_manager import ProxyManager
from session_manager import SessionManager
from fingerprint import generate_fingerprint, get_impersonate_target
from twitter_auth import do_full_twitter_auth
from degen_api import DegenAPI
from spinner import Spinner
from task_runner import TaskRunner


def create_session(proxy: str | None, fingerprint: dict, acc_name: str = "") -> Session:
    """Create a curl_cffi session with proxy and impersonation"""
    proxies = {"http": proxy, "https": proxy} if proxy else None
    
    # Match TLS fingerprint to the User-Agent Chrome version
    chrome_ver = fingerprint.get("chrome_version", 120)
    impersonate_target = get_impersonate_target(chrome_ver)
    
    try:
        session = Session(
            impersonate=impersonate_target,
            proxies=proxies,
            timeout=30,
        )
    except Exception:
        # Fallback if version not supported by curl_cffi
        session = Session(
            impersonate="chrome120",
            proxies=proxies,
            timeout=30,
        )
    return session


def get_wallet_address(private_key: str) -> str:
    """Derive ETH address from private key"""
    if not private_key:
        # Generate a random address (just for connecting, not for funds)
        import secrets
        return "0x" + secrets.token_hex(20)
    try:
        from eth_account import Account as EthAccount
        acct = EthAccount.from_key(private_key)
        return acct.address
    except ImportError:
        # If eth_account not installed, just use the key as-is if it looks like an address
        if private_key.startswith("0x") and len(private_key) == 42:
            return private_key
        # Generate deterministic address from key
        import hashlib
        h = hashlib.sha256(private_key.encode()).hexdigest()
        return "0x" + h[:40]
    except Exception:
        import secrets
        return "0x" + secrets.token_hex(20)


def process_account_full(account: Account, proxy: str | None) -> dict:
    """
    Full farming flow for one account:
    1. Login via Twitter OAuth
    2. Connect wallet
    3. Complete onboarding
    4. Spin wheel
    5. Complete tasks
    """
    acc_name = account.display_name
    result = {"account": acc_name, "success": False, "points": 0, "spin": None, "tasks": 0}

    try:
        fp = generate_fingerprint()
        session = create_session(proxy, fp, acc_name)
        sm = SessionManager(account.login)

        # Check if already authenticated
        if sm.is_authenticated():
            logger.info("Found cached session! Skipping this account (Menu 1 is for registering new accounts only).", acc_name)
            result["success"] = True  # Considered a "skip", no error
            result["skipped"] = True
            return result
        else:
            logger.info("No cached session, starting fresh auth...", acc_name)
            if not _do_auth(session, fp, account, sm, acc_name):
                return result
            api = DegenAPI(session, fp, acc_name)

        # Get user info
        user = api.get_me()
        if not user:
            logger.error("Failed to get user info after auth", acc_name)
            return result

        sm.set_user_id(user.get("_id", ""))
        sm.set_points(user.get("points", 0))

        # Connect wallet if needed
        if not user.get("walletAddress") and not sm.has_wallet():
            wallet_addr = get_wallet_address(account.wallet_private_key)
            logger.info(f"Connecting wallet: {wallet_addr[:10]}...", acc_name)
            if api.connect_wallet(wallet_addr):
                sm.set_wallet_connected(True)
            time.sleep(1)

        # Complete onboarding if needed
        if not sm.is_onboarded():
            logger.info("Completing onboarding...", acc_name)
            if api.complete_onboarding():
                sm.set_onboarded(True)
            time.sleep(1)

        # Spin the wheel
        spinner = Spinner(api, sm, acc_name)
        spin_result = spinner.check_and_spin()
        if spin_result:
            result["spin"] = spin_result.get("result", {})
        else:
            cd_info = spinner.get_cooldown_info()
            logger.info(f"Spin status: {cd_info}", acc_name)

        time.sleep(1)

        # Complete tasks
        tr = TaskRunner(api, sm, acc_name)
        completed = tr.run_all_tasks()
        result["tasks"] = completed

        # --- Organic Activity (Simulate Human Behavior) ---
        # Randomly like 1-3 dreams to keep the account active and avoid bot detection
        if random.random() < 0.8:  # 80% chance to do this, 20% skip
            likes_count = random.randint(1, 3)
            logger.info(f"❤️ Organic activity: Reading feed and liking {likes_count} random dreams...", acc_name)
            time.sleep(random.uniform(2.0, 5.0))
            
            try:
                dreams = api.get_explore_dreams(limit=50)
                if dreams and isinstance(dreams, list):
                    # Try to filter out dreams we already upvoted
                    unliked = [d for d in dreams if not d.get("hasUpvoted")]
                    if not unliked:
                        unliked = dreams # Fallback if hasUpvoted flag is missing
                        
                    random.shuffle(unliked)
                    liked_now = 0
                    
                    for d in unliked:
                        if liked_now >= likes_count:
                            break
                            
                        dream_id = d.get("_id") or d.get("id")
                        if not dream_id:
                            continue
                            
                        # Simulate reading time
                        time.sleep(random.uniform(3.0, 7.0))
                        
                        if api.upvote_dream(dream_id):
                            liked_now += 1
                            logger.info(f"👍 Upvoted dream {dream_id[:8]}... ({liked_now}/{likes_count})", acc_name)
                            
                    if liked_now == 0:
                        logger.debug("Could not upvote any dreams (maybe already liked all).", acc_name)
                else:
                    logger.debug("No dreams returned for organic activity.", acc_name)
            except Exception as e:
                logger.debug(f"Organic activity error: {e}", acc_name)
        # --------------------------------------------------

        # Final stats
        user = api.get_me()
        if user:
            result["points"] = user.get("points", 0)

        cookies_dict = session.cookies.get_dict()
        sm.set_cookies(cookies_dict)

        result["success"] = True
        logger.success(
            f"✅ Done! Points: {result['points']} | Tasks: {completed} | "
            f"Spin: {'✅' if spin_result else '⏳'}",
            acc_name,
        )

    except Exception as e:
        logger.error(f"Fatal error: {e}", acc_name)

    return result


def _do_auth(session: Session, fp: dict, account: Account, sm: SessionManager, acc_name: str) -> bool:
    """Perform Twitter OAuth authentication with referral page visit"""
    # Step 0: Visit referral page FIRST to register the ref code
    logger.info("Step 0: Visiting referral page...", acc_name)
    api = DegenAPI(session, fp, acc_name)
    api.visit_referral_page()
    time.sleep(1)

    # Step 1-4: Full Twitter OAuth
    logger.info("Starting Twitter OAuth authentication...", acc_name)
    logger.debug(f"Login: {account.login}", acc_name)
    logger.debug(f"Has 2FA: {'yes' if account.totp_secret else 'no'}", acc_name)
    logger.debug(f"Has Twitter cookies: {account.has_twitter_cookies}", acc_name)
    logger.debug(f"Has wallet key: {'yes' if account.wallet_private_key else 'no'}", acc_name)

    success = do_full_twitter_auth(
        session=session,
        fingerprint=fp,
        username=account.login,
        password=account.password,
        totp_secret=account.totp_secret,
        account_name=acc_name,
        ct0=account.ct0,
        auth_token=account.auth_token,
        ref_code=REFERRAL_CODE,
    )

    if success:
        # Save cookies
        cookies_dict = session.cookies.get_dict()
        logger.debug(f"Saving {len(cookies_dict)} cookies to session", acc_name)
        sm.set_cookies(cookies_dict)
        logger.success("Authentication successful! ✅", acc_name)
    else:
        logger.error("Authentication failed! ❌", acc_name)
        logger.debug("Check Twitter credentials and 2FA secret", acc_name)

    return success


def process_account_spin_only(account: Account, proxy: str | None) -> dict:
    """Only spin the wheel (for daily farming)"""
    acc_name = account.display_name
    result = {"account": acc_name, "success": False, "spin": None}

    try:
        fp = generate_fingerprint()
        session = create_session(proxy, fp)
        sm = SessionManager(account.login)

        if not sm.is_authenticated():
            logger.warn("No cached session. Need to do full auth first!", acc_name)
            if not _do_auth(session, fp, account, sm, acc_name):
                return result
        else:
            for name, value in sm.get_cookies().items():
                session.cookies.set(name, value)

        api = DegenAPI(session, fp, acc_name)

        # Verify session
        user = api.get_me()
        if not user:
            logger.warn("Session expired, re-authenticating...", acc_name)
            session = create_session(proxy, fp)
            if not _do_auth(session, fp, account, sm, acc_name):
                return result
            api = DegenAPI(session, fp, acc_name)

        # Randomize Spin and Dream
        
        def do_spin():
            spinner = Spinner(api, sm, acc_name)
            spin_result = spinner.check_and_spin()
            if spin_result:
                result["spin"] = spin_result.get("result", {})
                result["success"] = True
            else:
                cd_info = spinner.get_cooldown_info()
                logger.info(f"Spin: {cd_info}", acc_name)
                
        def do_dream():
            logger.info("Attempting daily independent dream upload...", acc_name)
            text, img = api._get_dream_content()
            if text and img:
                res = api.upload_dream(text, img)
                if res and res.get("success"):
                    logger.success("Daily independent dream posted! ✅", acc_name)
                    result["success"] = True
                    
            # Also try to claim the associated task if it happens to be available today
            tr = TaskRunner(api, sm, acc_name)
            tr.run_task_by_name("Submit Your Dream")
                
        actions = [do_spin, do_dream]
        random.shuffle(actions)
        
        for action in actions:
            action()
            time.sleep(2)

        # Safely extract cookies
        cookies_dict = session.cookies.get_dict()
        sm.set_cookies(cookies_dict)

    except Exception as e:
        logger.error(f"Error: {e}", acc_name)

    return result


def process_account_tasks_only(account: Account, proxy: str | None) -> dict:
    """Only complete tasks"""
    acc_name = account.display_name
    result = {"account": acc_name, "success": False, "tasks": 0}

    try:
        fp = generate_fingerprint()
        session = create_session(proxy, fp)
        sm = SessionManager(account.login)

        if not sm.is_authenticated():
            logger.warn("No cached session. Need to do full auth first!", acc_name)
            if not _do_auth(session, fp, account, sm, acc_name):
                return result
        else:
            for name, value in sm.get_cookies().items():
                session.cookies.set(name, value)

        api = DegenAPI(session, fp, acc_name)

        user = api.get_me()
        if not user:
            session = create_session(proxy, fp)
            if not _do_auth(session, fp, account, sm, acc_name):
                return result
            api = DegenAPI(session, fp, acc_name)

        tr = TaskRunner(api, sm, acc_name)
        completed = tr.run_all_tasks()
        result["tasks"] = completed
        result["success"] = True

        # Safely extract cookies
        cookies_dict = session.cookies.get_dict()
        sm.set_cookies(cookies_dict)

    except Exception as e:
        logger.error(f"Error: {e}", acc_name)

    return result


def run_multithreaded(accounts: list[Account], proxy_mgr: ProxyManager, mode: str, threads: int):
    """Run accounts in parallel using ThreadPoolExecutor"""
    mode_funcs = {
        "full": process_account_full,
        "spin": process_account_spin_only,
        "tasks": process_account_tasks_only,
    }
    func = mode_funcs[mode]

    logger.info(f"Starting {len(accounts)} accounts with {threads} threads (mode: {mode})")
    print()

    results = []
    with ThreadPoolExecutor(max_workers=threads) as executor:
        futures = {}
        for acc in accounts:
            proxy = proxy_mgr.get()
            future = executor.submit(func, acc, proxy)
            futures[future] = acc.display_name

        for future in as_completed(futures):
            acc_name = futures[future]
            try:
                result = future.result()
                results.append(result)
            except Exception as e:
                logger.error(f"Thread error: {e}", acc_name)
                results.append({"account": acc_name, "success": False})

    # Print summary
    print()
    logger.info("=" * 50)
    logger.info("📊 RESULTS SUMMARY")
    logger.info("=" * 50)

    success_count = sum(1 for r in results if r.get("success"))
    total_points = sum(r.get("points", 0) for r in results)
    total_tasks = sum(r.get("tasks", 0) for r in results)

    for r in results:
        acc = r.get("account", "?")
        
        if r.get("skipped"):
            print(f"  ⏭  {acc}: Skipped (already registered)")
            continue
            
        status = "✅" if r.get("success") else "❌"
        pts = r.get("points", 0)
        tasks = r.get("tasks", 0)
        spin = r.get("spin")
        spin_str = ""
        if spin:
            spin_str = f" | Spin: {spin.get('label', '?')}"
            if spin.get("prizeType") in ("merch", "whitelist"):
                spin_str = f" | 🏆 {spin.get('label', '?')}"

        print(f"  {status} {acc}: {pts} pts, {tasks} tasks{spin_str}")

    print()
    logger.info(f"Success: {success_count}/{len(results)} | Total points: {total_points} | Total tasks: {total_tasks}")
    print()


def main():
    logger.banner()

    # Load accounts and proxies
    accounts = load_accounts()
    proxy_mgr = ProxyManager()

    if not accounts:
        logger.error("No accounts found! Add accounts to data/accounts.txt")
        logger.info("Format: login:password:email_password:2fa_secret:phone:profile_id")
        sys.exit(1)

    while True:
        print(f"""
{logger.Colors.BOLD}{logger.Colors.MAGENTA}╔══════════════════════════════════════╗
║            SELECT MODE               ║
╠══════════════════════════════════════╣
║  1. 🚀 Full Farm (Auth+Wallet+       ║
║         Spin+Tasks)                   ║
║  2. 🎰 Spin & Dream (Randomized)     ║
║  3. ✅ Tasks Only                     ║
║  4. 📊 Check Balances & Stats         ║
║  5. 🔄 Clear Sessions (re-auth)      ║
║  0. ❌ Exit                           ║
╚══════════════════════════════════════╝{logger.Colors.RESET}
""")

        try:
            choice = input(f"{logger.Colors.CYAN}> Choice: {logger.Colors.RESET}").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            break

        if choice == "0":
            logger.info("Bye! 👋")
            break

        elif choice in ("1", "2", "3"):
            mode_map = {"1": "full", "2": "spin", "3": "tasks"}
            mode = mode_map[choice]

            try:
                threads_input = input(
                    f"{logger.Colors.CYAN}> Threads (1-{len(accounts)}, default=1): {logger.Colors.RESET}"
                ).strip()
                threads = int(threads_input) if threads_input else 1
                threads = max(1, min(threads, len(accounts)))
            except ValueError:
                threads = 1

            print()
            run_multithreaded(accounts, proxy_mgr, mode, threads)

        elif choice == "4":
            # Check balances & Export Leaderboard
            import csv
            results_list = []
            logger.info("Checking balances, gathering leaderboard ranks & best spins...")
            
            for acc in accounts:
                fp = generate_fingerprint()
                session = create_session(proxy_mgr.get(), fp)
                sm = SessionManager(acc.login)

                if sm.is_authenticated():
                    for name, value in sm.get_cookies().items():
                        session.cookies.set(name, value)
                    api = DegenAPI(session, fp, acc.display_name)
                    
                    user = api.get_me()
                    if user:
                        wallet = user.get("walletAddress", "None") or "None"
                        points = user.get("points", 0)
                        
                        # 1. Fetch Leaderboard Place
                        rank = "?"
                        if user.get("rank"): rank = user.get("rank")
                        elif user.get("stats", {}).get("rank"): rank = user["stats"]["rank"]
                        
                        # 2. Get Spin History to find Best Prize
                        spin_history = api.get_spin_history(limit=100) or {}
                        # history key could be "history" or "spins" or "data"
                        spins = spin_history.get("history", []) or spin_history.get("spins", []) or spin_history.get("data", [])
                        
                        best_spin = "None"
                        best_pts = -1
                        
                        for s in spins:
                            ptype = s.get("prizeType", "points")
                            pts_val = s.get("points", 0)
                            
                            if ptype == "whitelist":
                                best_spin = "Whitelist 🏆"
                            elif ptype == "merch" and best_spin != "Whitelist 🏆":
                                best_spin = "Merch 👕"
                            elif ptype == "points" and best_spin not in ("Whitelist 🏆", "Merch 👕"):
                                if pts_val > best_pts:
                                    best_pts = pts_val
                                    best_spin = f"{pts_val} Points"
                        
                        results_list.append({
                            "Account": acc.display_name,
                            "Wallet": wallet,
                            "Rank": rank,
                            "Points": points,
                            "Best Spin": best_spin
                        })

                        logger.info(
                            f"Points: {points} | Rank: #{rank} | Wallet: {wallet[:6]}...{wallet[-4:] if len(wallet)>10 else ''} | "
                            f"Best Spin: {best_spin}",
                            acc.display_name,
                        )
                    else:
                        logger.warn("Session expired", acc.display_name)
                else:
                    logger.warn("No cached session", acc.display_name)
                    
            if results_list:
                csv_path = "data/leaderboard_stats.csv"
                try:
                    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                        writer = csv.DictWriter(f, fieldnames=["Account", "Wallet", "Rank", "Points", "Best Spin"])
                        writer.writeheader()
                        writer.writerows(results_list)
                    print()
                    logger.success(f"Successfully saved stats for {len(results_list)} accounts to {logger.Colors.MAGENTA}{csv_path}{logger.Colors.RESET}!")
                except Exception as e:
                    logger.error(f"Failed to save CSV: {e}")

        elif choice == "5":
            confirm = input(f"{logger.Colors.YELLOW}Clear all sessions? (y/N): {logger.Colors.RESET}").strip()
            if confirm.lower() == "y":
                for acc in accounts:
                    sm = SessionManager(acc.login)
                    sm.clear()
                logger.success("All sessions cleared!")

        else:
            logger.warn("Invalid choice")


if __name__ == "__main__":
    main()
