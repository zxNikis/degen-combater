import json
import random
import urllib.request
import urllib.parse
import re
import base64
import logger
import config

_cached_top_proxies = None

def _get_top_proxies_dict() -> dict | None:
    """Read proxies without ProxyManager to avoid spamming the log and pick one of the top 5."""
    global _cached_top_proxies
    
    if _cached_top_proxies is None:
        _cached_top_proxies = []
        try:
            import os
            proxy_file = os.path.join(os.path.dirname(__file__), "data", "proxies.txt")
            if os.path.exists(proxy_file):
                with open(proxy_file, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#"):
                            _cached_top_proxies.append(line)
                            if len(_cached_top_proxies) >= 5:
                                break
        except Exception:
            pass

    if _cached_top_proxies:
        chosen = random.choice(_cached_top_proxies)
        
        # Format normalization
        if chosen.startswith("http"):
            p = chosen
        else:
            parts = chosen.split(":")
            if len(parts) == 4:
                p = f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"
            else:
                p = f"http://{chosen}"
                
        return {"http": p, "https": p}
        
    return None


# Varied prompts to get completely different styles and topics, not just crypto
USER_PROMPTS = [
    "Write a dream about traveling to a completely unknown beautiful country",
    "Write a funny wish about having a superpower in everyday life",
    "Write a heartfelt dream about family and a cozy home",
    "Write a creative dream about exploring the deep ocean",
    "Write a casual dream about discovering a hidden talent",
    "Write a dream about living in a high-tech cyberpunk future city",
    "Write a wholesome dream about adopting funny pets",
    "Write a dream about finding peace in nature away from the city",
    "Write a dream about building a crazy invention in your garage",
    "Write a funny dream about winning the lottery and buying something silly",
    "Write a wish about connecting with people around the world",
    "Write an optimistic dream about the future of humanity and space travel",
    "Write a chill dream about endless summer and surfing",
    "Write a dream about creating perfect art or music",
    "Write a crazy dream about accidentally discovering time travel",
]

def generate_dream_text(session, account_name: str = "") -> tuple[str, str]:
    """Generate a unique dream text and its matching image prompt. 
    Returns (post_text, image_prompt_for_generator).
    """
    
    if config.USE_OPENROUTER_AI and config.OPENROUTER_API_KEY:
        try:
            logger.debug(f"Calling OpenRouter AI for high-quality dream...", account_name)
            sys_prompt = """You are writing a short dream/wish post for a crypto social platform called Degen.tips (@degentokenbase).

Rules for the text post (the 'post' field):
- Max 250 characters
- CRITICAL DIVERSITY: NEVER start every post with "I dream of a world" or "Dreaming of". Use entirely different sentence structures every time: personal stories, quick shower thoughts, manifestos, philosophical musings, or short observations.
- Must sound like a personal aspiration, life goal, or deep thought.
- Tone should vary widely: sometimes funny, sometimes highly emotional, sometimes analytical, or casual ("ngl...").
- Subtly reference tech, crypto, degens, or on-chain culture WITHOUT being overly promotional.
- Do NOT use hashtags or @mentions.
- Write in English.

Rules for the image prompt (the 'image_prompt' field):
- Create a SHORT image generation prompt (1-3 sentences) that visually represents the MAIN THEME of your text post. The image MUST directly illustrate the dream/wish content — if the text is about surfing, show surfing; if about space, show space, etc.
- SECONDARY ACCENT: Somewhere in the scene, include the Degen mascot — a cute chubby sloth with big black eyes, beige fur, wearing a small purple top hat with a gold band. The sloth should blend naturally into the scene (e.g. sitting in the corner, peeking from behind something, riding along, watching the scene). It should NOT dominate the composition — think of it as a fun Easter egg / cameo.
- Use purple/lavender as a subtle accent color in the palette.
- CRITICAL DIVERSITY in art styles: watercolor, 3D render, claymation, oil painting, vector art, cyberpunk, anime, sketch, etc.
- Ensure the result is cinematic, high quality, and creative.

You MUST return EXACTLY a JSON format: {"post": "the short post text", "image_prompt": "the detailed image prompt"}"""
            
            headers = {
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://dream.degen.tips",
                "X-OpenRouter-Title": "DegenCombater",
            }
            payload = {
                "model": config.OPENROUTER_MODEL,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": "Generate a unique creative post and corresponding image prompt. Make it stand out!"}
                ]
            }
            
            # Using random top 5 proxy to save residential bandwidth
            proxy_dict = _get_top_proxies_dict()
            resp = session.post("https://openrouter.ai/api/v1/chat/completions", json=payload, headers=headers, proxies=proxy_dict, timeout=40)
            if resp.status_code == 200:
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                
                # Cleanup markdown blocks
                clean_content = re.sub(r"^```(?:json)?|```$", "", content.strip(), flags=re.MULTILINE).strip()
                try:
                    parsed = json.loads(clean_content)
                    post_text = parsed.get("post", "").strip()
                    image_prompt = parsed.get("image_prompt", "").strip()
                    
                    if post_text and image_prompt:
                        logger.info(f"OpenRouter AI Gen: [Text: {post_text[:30]}...] [Img: {image_prompt[:30]}...]", account_name)
                        return post_text, image_prompt
                except Exception as e:
                    logger.warn(f"OpenRouter JSON parse failed: {e} -> Raw: {content}", account_name)
            else:
                logger.error(f"OpenRouter API Error {resp.status_code}: {resp.text}", account_name)
                    
        except Exception as e:
            logger.error(f"OpenRouter generation failed: {e}. Falling back...", account_name)

    # Fallback to older text pollinations AI
    base_prompt = random.choice(USER_PROMPTS)
    full_prompt = base_prompt + ". Write exactly 1-2 brief sentences, under 150 characters total. It should be written casually from a first-person perspective."
    
    encoded_prompt = urllib.parse.quote(full_prompt)
    url = f"https://text.pollinations.ai/{encoded_prompt}"

    try:
        resp = session.get(
            url, 
            timeout=20, 
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        )
        
        text = resp.content.decode('utf-8', errors='ignore').strip()
        if text and len(text) > 10:
            text = text.strip('"\'')
            return text, text # use the post text itself as image prompt
        else:
            logger.debug(f"AI empty/short: '{text}'", account_name)

    except Exception as e:
        logger.debug(f"AI generation error: {e}", account_name)

    return None

def is_image_data(data: bytes) -> bool:
    """Ensure downloaded data is actually an image, not Cloudflare HTML block pages."""
    if not data or len(data) < 1000:
        return False
    return (data.startswith(b'\xff\xd8') or 
            data.startswith(b'\x89PNG') or 
            data.startswith(b'RIFF') or 
            data.startswith(b'GIF8'))

def _save_local_image(data: bytes):
    try:
        import os
        base_dir = os.path.dirname(os.path.abspath(__file__))
        data_dir = os.path.join(base_dir, "data")
        os.makedirs(data_dir, exist_ok=True)
        with open(os.path.join(data_dir, "latest_dream.png"), "wb") as f:
            f.write(data)
    except Exception:
        pass

def _generate_image_via_openrouter(session, prompt: str, account_name: str = "") -> bytes | None:
    """Генерация изображения через OpenRouter /v1/chat/completions + modalities"""
    try:
        model = getattr(config, "OPENROUTER_IMAGE_MODEL", "google/gemini-2.5-flash-image")
        headers = {
            "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://dream.degen.tips",
            "X-OpenRouter-Title": "DegenCombater",
        }
        payload = {
            "model": model,
            "messages": [
            {"role": "user", "content": prompt[:900]}
        ],
            "modalities": ["image", "text"],  # ← для Gemini именно так
                }

        logger.info(f"Generating image via OpenRouter ({model}). Please wait, this may take 1-4 minutes...", account_name)
        proxy_dict = _get_top_proxies_dict()
        import requests as std_requests
        resp = std_requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            json=payload,
            headers=headers,
            proxies=proxy_dict,
            timeout=300
        )

        if resp.status_code == 200:
            data = resp.json()
            message = data.get("choices", [{}])[0].get("message", {})
            
            # Правильная структура: message.images[0]["image_url"]["url"]
            images = message.get("images", [])
            if images:
                img_entry = images[0]
                # Формат: {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
                if isinstance(img_entry, dict):
                    data_url = img_entry.get("image_url", {}).get("url", "")
                else:
                    data_url = img_entry  # fallback если просто строка
                
                if data_url.startswith("data:image"):
                    b64 = data_url.split(",", 1)[1]
                    logger.info(f"OpenRouter image OK (data_uri base64) via {model}!", account_name)
                    return base64.b64decode(b64)
                elif data_url.startswith("http"):
                    img_resp = session.get(data_url, timeout=30)
                    if img_resp.status_code == 200:
                        logger.info(f"OpenRouter image OK (http url) via {model}!", account_name)
                        return img_resp.content
                else:
                    # Raw base64 без префикса (bytedance seedream и др.)
                    try:
                        img_bytes = base64.b64decode(data_url)
                        if img_bytes[:3] in (b'\xff\xd8\xff', b'\x89PN', b'RIFF', b'\x00\x00\x01'):
                            logger.info(f"OpenRouter image OK (raw b64) via {model}!", account_name)
                            return img_bytes
                        
                        if img_bytes[:8] == b'\x89PNG\r\n\x1a\n':
                            logger.info(f"OpenRouter image OK (raw b64 PNG) via {model}!", account_name)
                            return img_bytes
                    except Exception:
                        pass
            if "content" in message and not images:
                logger.warn(f"OpenRouter model returned text instead of image (refusal/error). Falling back...", account_name)
            else:
                logger.error(f"OpenRouter unexpected response structure: {message}", account_name)
        else:
            logger.error(f"OpenRouter image {resp.status_code}: {resp.text[:300]}", account_name)

    except Exception as e:
        logger.error(f"OpenRouter image exception: {e}", account_name)

    return None

def download_random_image(session, account_name: str = "", dream_text: str = None) -> bytes | None:
    """Download a generated image using Lexica API or fallbacks."""
    keywords = ["cute sloth purple top hat crypto art", "adorable chubby sloth wearing purple top hat dreaming", 
                "cartoon sloth purple top hat cyberpunk city", "kawaii sloth purple top hat space galaxy",
                "sloth mascot purple top hat surfing ocean waves", "cute sloth purple top hat magical forest",
                "degen sloth purple top hat neon graffiti", "chubby sloth purple top hat exploring mountains",
                "sloth in purple top hat digital art masterpiece"]
    
    # 1. Prepare query for Lexica Search and Pexels
    stop_words = {"i", "a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "from", "by", "about", "as", "into", "like", "through", "after", "over", "between", "out", "against", "during", "without", "before", "under", "around", "among", "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those", "is", "am", "are", "was", "were", "be", "being", "been", "have", "has", "had", "do", "does", "did", "of", "in", "with", "dream", "what", "if", "world", "where", "one", "day", "some", "nights", "sometimes", "wonder", "think", "every", "time", "just", "really", "want"}
    
    if dream_text:
        # Extract meaningful nouns/adjectives by stripping stop words and short words
        words = [w.lower().strip(".,!?\"'") for w in dream_text.split()]
        meaningful_words = [w for w in words if len(w) > 3 and w not in stop_words]
        
        if len(meaningful_words) >= 2:
            kw = " ".join(random.sample(meaningful_words[:10], 2)) # Pick 2 random meaningful words from the beginning
        elif len(meaningful_words) == 1:
            kw = meaningful_words[0]
        else:
            kw = random.choice(keywords)
    else:
        kw = random.choice(keywords)

    encoded_kw = urllib.parse.quote(kw)
    lexica_url = f"https://lexica.art/api/v1/search?q={encoded_kw}"

    # Generate a rich prompt string for generation endpoints
    base_prompt_suffix = " Include a small cute chubby sloth mascot wearing a purple top hat with gold band somewhere in the scene as a fun cameo (not the main focus). Use purple/lavender accent colors. Stunning masterpiece, highest quality."
    prompt_str = f"A beautiful cinematic illustration directly depicting this dream: {dream_text[:300]}. {base_prompt_suffix}" if dream_text else random.choice(keywords)

    # 0. Try Paid Generation Endpoint (OpenRouter Native)
    if getattr(config, "USE_OPENROUTER_IMAGE", False) and getattr(config, "OPENROUTER_API_KEY", ""):
        logger.debug(f"Attempting OpenRouter premium image generation...", account_name)
        result = _generate_image_via_openrouter(session, prompt_str, account_name)
        if result and is_image_data(result):
            # Optimize image size (Gemini returns ~2MB which causes upload connection resets)
            try:
                import io
                from PIL import Image
                img = Image.open(io.BytesIO(result))
                if img.mode in ("RGBA", "P"): 
                    img = img.convert("RGB")
                img.thumbnail((512, 512))
                out = io.BytesIO()
                img.save(out, format="JPEG", quality=70)
                result = out.getvalue()
                logger.debug(f"Optimized image down to {len(result)//1024}KB", account_name)
            except Exception as e:
                logger.debug(f"Optimization failed: {e}", account_name)

            _save_local_image(result)
            return result
        logger.warn("OpenRouter image failed or returned none. Falling back...", account_name)

    # 1. Try Pexels API (Highest Quality Stock Photos)
    pexels_key = getattr(config, "PEXELS_API_KEY", "")
    if pexels_key:
        try:
            logger.debug(f"Searching Pexels for: {kw}", account_name)
            p_headers = {"Authorization": pexels_key}
            p_url = f"https://api.pexels.com/v1/search?query={encoded_kw}&per_page=15"
            resp = session.get(p_url, headers=p_headers, timeout=20)
            
            if resp.status_code == 200:
                data = resp.json()
                photos = data.get("photos", [])
                if photos:
                    photo = random.choice(photos)
                    # Use 'large' or 'medium' version to balance quality and file size
                    img_url = photo.get("src", {}).get("large") or photo.get("src", {}).get("medium")
                    if img_url:
                        logger.debug(f"Downloading Pexels image...", account_name)
                        img_resp = session.get(img_url, timeout=30)
                        if img_resp.status_code == 200 and is_image_data(img_resp.content):
                            # Ensure it's not too giant even from Pexels
                            try:
                                import io
                                from PIL import Image
                                img = Image.open(io.BytesIO(img_resp.content))
                                if img.mode in ("RGBA", "P"): 
                                    img = img.convert("RGB")
                                img.thumbnail((512, 512))
                                out = io.BytesIO()
                                img.save(out, format="JPEG", quality=70)
                                optimized = out.getvalue()
                                _save_local_image(optimized)
                                return optimized
                            except Exception:
                                _save_local_image(img_resp.content)
                                return img_resp.content
            else:
                logger.debug(f"Pexels API error {resp.status_code}: {resp.text}", account_name)
        except Exception as e:
            logger.debug(f"Pexels API failed: {e}", account_name)

    # 2. Try Lexica API (Top Tier Midjourney Images)
    try:
        logger.debug(f"Searching Lexica.art for: {kw}", account_name)
        # Using curl_cffi native impersonation, DO NOT override User-Agent or Cloudflare will block us
        resp = session.get(lexica_url, timeout=20)
        if resp.status_code == 200:
            data = resp.json()
            images = data.get("images", [])
            if images:
                img_data = random.choice(images[:10])
                img_url = img_data.get("src")
                if img_url:
                    logger.debug(f"Downloading Lexica image...", account_name)
                    img_resp = session.get(img_url, timeout=30)
                    if img_resp.status_code == 200 and is_image_data(img_resp.content):
                        _save_local_image(img_resp.content)
                        return img_resp.content
    except Exception as e:
        logger.debug(f"Lexica API failed: {e}", account_name)

    # 2. Fallback to Pollinations AI (Reliable generation)
    logger.debug("Falling back to Pollinations AI generator...", account_name)
    try:
        seed = random.randint(1, 999999)
        url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt_str)}?seed={seed}&width=512&height=512&nologo=true"
        resp = session.get(url, timeout=90, allow_redirects=True)
        if resp.status_code == 200 and is_image_data(resp.content):
            _save_local_image(resp.content)
            return resp.content
    except Exception as e:
        logger.debug(f"Pollinations failed: {e}", account_name)

    # 3. Fallback to Wikimedia Commons (Reliable & fast)
    logger.debug("Falling back to Wikimedia Commons...", account_name)
    try:
        # Simplify keyword for wiki search
        wiki_kw = "cyberpunk neon" if "cyberpunk" in prompt_str.lower() else "abstract art"
        wiki_url = f"https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6&gsrsearch={urllib.parse.quote(wiki_kw)}&gsrlimit=20&prop=imageinfo&iiprop=url&format=json"
        
        resp = session.get(wiki_url, timeout=90)
        if resp.status_code == 200:
            pages = list(resp.json().get("query", {}).get("pages", {}).values())
            random.shuffle(pages)  # Randomize to get a different image each time
            
            for page in pages:
                img_info = page.get("imageinfo", [])
                if img_info:
                    img_url = img_info[0].get("url", "")
                    # Wikipedia has lots of SVG and PDF files, we only want JPG/PNG
                    if img_url.lower().endswith((".jpg", ".jpeg", ".png")):
                        logger.debug(f"Wiki image found: {img_url}", account_name)
                        img_resp = session.get(img_url, timeout=90, allow_redirects=True)
                        if img_resp.status_code == 200 and is_image_data(img_resp.content):
                            _save_local_image(img_resp.content)
                            return img_resp.content
    except Exception as e:
        logger.debug(f"Wikimedia failed: {e}", account_name)

    # 4. Last Resort Fallback to Picsum Photos (Real high-res photograph, NEVER blocks proxies)
    logger.debug("Falling back to Picsum Photos (Absolute Fallback)...", account_name)
    try:
        seed = random.randint(1, 999999)
        url = f"https://picsum.photos/seed/{seed}/512/512"
        resp = session.get(url, timeout=90, allow_redirects=True)
        if resp.status_code == 200 and is_image_data(resp.content):
            _save_local_image(resp.content)
            return resp.content
    except Exception as e:
        logger.debug(f"Picsum failed: {e}", account_name)

    logger.warn("All image sources failed", account_name)
    return None
