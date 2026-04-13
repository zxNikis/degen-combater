import json, sys
from urllib.parse import urlparse

with open("dream.degen.tips.har", "r", encoding="utf-8") as f:
    har = json.load(f)

entries = har["log"]["entries"]
seen = set()

for e in entries:
    url = e["request"]["url"]
    method = e["request"]["method"]
    status = e["response"]["status"]
    parsed = urlparse(url)
    
    if "dream.degen.tips" not in parsed.netloc:
        continue
    # skip static
    if any(url.endswith(x) for x in ['.js','.css','.png','.jpg','.svg','.ico','.woff','.woff2','.ttf','.webp','.gif']):
        continue
    if parsed.path.startswith('/_next/'):
        continue
        
    key = f"{method} {parsed.path}"
    if key in seen:
        continue
    seen.add(key)
    
    body = ""
    if method in ("POST","PUT","PATCH"):
        pd = e["request"].get("postData",{})
        if pd:
            body = pd.get("text","")[:800]
    
    resp = ""
    rc = e["response"].get("content",{})
    rt = rc.get("text","")
    if rt:
        resp = rt[:800]
    
    # Get cookies
    cookies = [c["name"] for c in e["response"].get("cookies",[])]
    set_cookies = [h["value"][:200] for h in e["response"].get("headers",[]) if h["name"].lower() == "set-cookie"]
    
    print(f"\n{'='*60}")
    print(f"{method} {url}")
    print(f"Status: {status}")
    if body:
        print(f"BODY: {body}")
    if resp:
        print(f"RESP: {resp}")
    if set_cookies:
        print(f"SET-COOKIE: {set_cookies}")
