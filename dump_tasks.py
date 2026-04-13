import json
from session_manager import SessionManager
from fingerprint import generate_fingerprint
from main import create_session
from degen_api import DegenAPI

def main():
    acc_name = "Demn283272"
    sm = SessionManager(acc_name)
    fp = generate_fingerprint()
    proxy = None
    session = create_session(proxy, fp, acc_name)
    
    cached_cookies = sm.get_cookies()
    for name, value in cached_cookies.items():
        session.cookies.set(name, value)
    
    import logger
    logger.DEBUG = False
    
    api = DegenAPI(session, fp, acc_name)
    user = api.get_me()
    
    tasks = api.get_tasks()
    with open('tasks.json', 'w', encoding='utf-8') as f:
        json.dump(tasks, f, indent=2)
    print("Tasks saved to tasks.json")

if __name__ == "__main__":
    main()
