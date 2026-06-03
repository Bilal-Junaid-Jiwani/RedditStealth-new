import asyncio
import json
import os
import random
import sqlite3
import time
import requests
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any

import nodriver as uc
from selectolax.parser import HTMLParser
# NAYA SDK IMPORT
from google import genai
from google.genai import types 
from dotenv import load_dotenv
import aiohttp
from colorama import Fore, Style, init

# Initialize Colorama
init(autoreset=True)

# Load Environment Variables
load_dotenv()
if not os.getenv("GEMINI_API_KEY"):
    load_dotenv("d:/RedditStealth/.env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")
DB_FILE = os.getenv("DB_FILE", "data/leads.db")

# --- Multi-Key Configuration ---
api_keys_str = os.getenv("GEMINI_API_KEY", "")
API_KEYS = [k.strip() for k in api_keys_str.split(",") if k.strip()]

# --- Gemini REST Client (Custom Implementation) ---
class GeminiREST:
    def __init__(self, api_keys):
        self.api_keys = [k.strip() for k in api_keys if k.strip()]
        self.current_index = 0
        self.base_url = "https://generativelanguage.googleapis.com/v1beta/models"

    def get_next_key(self):
        if not self.api_keys: return None
        key = self.api_keys[self.current_index]
        self.current_index = (self.current_index + 1) % len(self.api_keys)
        return key

    def generate_content(self, model_name, prompt):
        # Clean Prompt
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"response_mime_type": "application/json"}
        }
        
        # Retry across ALL keys
        for _ in range(len(self.api_keys) * 2): # Try every key twice
            key = self.get_next_key()
            if not key: return None
            
            url = f"{self.base_url}/{model_name}:generateContent?key={key}"
            headers = {"Content-Type": "application/json"}

            try:
                response = requests.post(url, headers=headers, json=payload, timeout=10)
                
                if response.status_code == 200:
                    return response.json()
                elif response.status_code == 429:
                    print(f"{Fore.YELLOW}Rate Limited (429) on Key ...{key[-4:]}. Rotating...")
                    time.sleep(1) 
                    continue
                else:
                    print(f"{Fore.RED}API Error {response.status_code}: {response.text[:100]}")
                    continue
            except Exception as e:
                print(f"{Fore.RED}Request Error: {e}")
                continue
        
        return None

# Initialize REST Client
gemini_client = None
if API_KEYS:
    gemini_client = GeminiREST(API_KEYS)
    print(f"{Fore.GREEN}✅ Gemini REST Client Initialized with {len(API_KEYS)} Keys")
else:
    print(f"{Fore.RED}❌ No API Keys Found")

# Configuration
SUBREDDITS = {
    "Furry": ["furry", "furry_catwalk", "FurryCommissions", "fursuit"],
    "WebDev": ["smallbusiness", "SaaS", "forhire", "DesignJobs", "web_design"],
    "Comics": ["ComicBookCollabs", "BookCovers", "HungryArtists", "comicwriting"],
    "Character": ["Live2D", "VirtualYoutubers", "characterdrawing", "dndcommissions"]
}

Target_Keywords = ["hiring", "looking for", "need", "ref sheet", "figma", "api", "budget"]
Exclude_Keywords = ["for hire", "hire me", "my portfolio", "commissions open", "selling"]

# --- Database Logic ---
def adapt_datetime(dt):
    return dt.isoformat()

def convert_datetime(s):
    return datetime.fromisoformat(s.decode())

sqlite3.register_adapter(datetime, adapt_datetime)
sqlite3.register_converter("TIMESTAMP", convert_datetime)

def init_db():
    os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
    conn = sqlite3.connect(DB_FILE, detect_types=sqlite3.PARSE_DECLTYPES)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS leads
                 (post_id TEXT PRIMARY KEY, title TEXT, author TEXT, subreddit TEXT, 
                 tier TEXT, status TEXT DEFAULT 'New', timestamp TIMESTAMP)''')
    conn.commit()
    conn.close()

def db_is_post_seen(post_id: str) -> bool:
    conn = sqlite3.connect(DB_FILE, detect_types=sqlite3.PARSE_DECLTYPES)
    c = conn.cursor()
    c.execute("SELECT 1 FROM leads WHERE post_id = ?", (post_id,))
    exists = c.fetchone() is not None
    conn.close()
    return exists

def db_add_lead(post: Dict, analysis: Dict):
    conn = sqlite3.connect(DB_FILE, detect_types=sqlite3.PARSE_DECLTYPES)
    c = conn.cursor()
    try:
        c.execute("INSERT OR IGNORE INTO leads (post_id, title, author, subreddit, tier, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                  (post['id'], post['title'], post['author'], post['subreddit'], analysis.get('tier', 'Unknown'), datetime.now()))
        conn.commit()
    except Exception as e:
        print(f"{Fore.RED}DB Error: {e}")
    finally:
        conn.close()

# --- Discord Alert ---
async def send_discord_alert(post: Dict, analysis: Dict, time_obj: datetime):
    if not DISCORD_WEBHOOK_URL: return
    
    color = 0x00FF00 if analysis.get("tier") == "Diamond" else 0xFFD700
    now = datetime.now(timezone.utc)
    if time_obj.tzinfo is None: time_obj = time_obj.replace(tzinfo=timezone.utc)
    
    minutes = int((now - time_obj).total_seconds() / 60)
    freshness = f"🔥 {minutes} mins ago" if minutes < 60 else f"{int(minutes/60)} hours ago"
    
    embed = {
        "title": f"💎 {analysis.get('tier')} Lead: {post['title'][:50]}...",
        "url": post['url'],
        "color": color,
        "fields": [
            {"name": "Subreddit", "value": f"r/{post['subreddit']}", "inline": True},
            {"name": "Freshness", "value": freshness, "inline": True},
            {"name": "Why it's a Lead", "value": analysis.get("reason", "N/A"), "inline": False},
            {"name": "Sales Hook", "value": analysis.get("sales_hook", "N/A"), "inline": False}
        ],
        "footer": {"text": "Stealth Scraper • Ghost Mode"}
    }
    
    print(f"{Fore.MAGENTA}🔔 Sending Discord Alert: {post['title'][:30]}...")
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(DISCORD_WEBHOOK_URL, json={"embeds": [embed], "content": f"Found a {analysis.get('tier')} Lead!"}) as response:
                if response.status >= 400:
                    text = await response.text()
                    print(f"{Fore.RED}Discord Error {response.status}: {text}")
                else:
                    print(f"{Fore.GREEN}✅ Alert Sent!")
    except Exception as e:
        print(f"{Fore.RED}Discord Connection Error: {e}")

# --- Updated AI Analysis ---
# --- Updated AI Analysis (Multi-Key) ---
# --- Updated AI Analysis (REST API) ---
async def analyze_with_gemini(post_text: str) -> Dict:
    if not gemini_client: return {"is_buyer": False, "tier": "NoKey"}

    prompt = f"""
    Analyze this Reddit post for business intent. JSON ONLY output.
    Post: "{post_text}"
    
    Tiers:
    - DIAMOND: High intent (Ref Sheet, API, Figma to React, Script finished).
    - GOLD: Genuine interest (Looking for artist, need logo).
    - TRASH: Sellers, Scams, Revenue Share, 'For Hire'.
    
    Output: {{ "is_buyer": bool, "tier": "Diamond/Gold/Trash", "category": "string", "reason": "string", "sales_hook": "string" }}
    """
    
    # Use the CONFIRMED working model
    MODEL_ID = "gemini-2.5-flash" 
    
    try:
        # 1.5s delay is usually enough for REST with rotation
        await asyncio.sleep(1.5)
        
        response = gemini_client.generate_content(MODEL_ID, prompt)
        
        if not response:
            return {"is_buyer": False, "tier": "RateLimited_AllKeys"}
            
        # Parse Response
        try:
            # REST response structure: {'candidates': [{'content': {'parts': [{'text': '...'}]}}]}
            text = response['candidates'][0]['content']['parts'][0]['text']
            if "```json" in text: text = text.split("```json")[1].split("```")[0]
            elif "```" in text: text = text.split("```")[1].split("```")[0]
            
            return json.loads(text.strip())
        except (KeyError, IndexError, TypeError):
            print(f"{Fore.RED}Invalid API Response Structure: {str(response)[:100]}")
            return {"is_buyer": False, "tier": "Error"}
            
    except Exception as e:
        print(f"{Fore.RED}Analysis Error: {e}")
        return {"is_buyer": False, "tier": "Error"}

# --- Browser Logic ---
async def scroll_page(page):
    try:
        for _ in range(random.randint(2, 4)):
            await page.evaluate(f"window.scrollBy(0, {random.randint(400, 800)})")
            await asyncio.sleep(random.uniform(0.5, 1.2))
    except: pass

async def process_subreddit(browser, subreddit: str):
    url = f"https://www.reddit.com/r/{subreddit}/new/"
    print(f"{Fore.CYAN}Scanning r/{subreddit}...")
    
    try:
        page = await browser.get(url)
        await asyncio.sleep(3)
        await scroll_page(page)
        
        content = await page.get_content()
        tree = HTMLParser(content)
        posts = tree.css("shreddit-post") or tree.css("div.Post")

        for post in posts:
            title = post.attributes.get("post-title", "")
            post_id = post.attributes.get("id", "")
            author = post.attributes.get("author", "")
            permalink = post.attributes.get("permalink", "")
            created_at = post.attributes.get("created-timestamp", "")

            if not title or db_is_post_seen(post_id): continue

            # Time filter
            post_time = datetime.now(timezone.utc)
            if created_at:
                try: post_time = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                except: pass
            
            if post_time < datetime.now(timezone.utc) - timedelta(hours=24): continue

            # Keyword Pre-filter
            text_lower = title.lower()
            if any(bad in text_lower for bad in Exclude_Keywords):
                db_add_lead({"id": post_id, "title": title, "author": author, "subreddit": subreddit}, {"tier": "Trash-Keyword"})
                continue

            print(f"{Fore.YELLOW}Analyzing: {title[:50]}...")
            analysis = await analyze_with_gemini(title)
            
            post_item = {"id": post_id, "title": title, "author": author, "subreddit": subreddit, "url": f"https://reddit.com{permalink}"}
            db_add_lead(post_item, analysis)

            # Check Tier (Case-Insensitive)
            tier = analysis.get("tier", "").lower()
            if tier in ["diamond", "gold"]:
                print(f"{Fore.GREEN}💎 LEAD FOUND: {title}")
                await send_discord_alert(post_item, analysis, post_time)
            else:
                print(f"{Fore.RED}Filtered: {analysis.get('tier')}")

    except Exception as e:
        print(f"{Fore.RED}Subreddit Error: {e}")

async def main_loop():
    init_db()
    browser = None
    
    while True:
        try:
            if not browser:
                print(f"{Fore.MAGENTA}Launching Browser...")
                browser = await uc.start(headless=False, user_data_dir=os.path.abspath("./chrome_session"))
            
            for category, subs in SUBREDDITS.items():
                print(f"\n{Fore.BLUE}--- Zone: {category} ---")
                for sub in subs:
                    await process_subreddit(browser, sub)
                    await asyncio.sleep(random.randint(10, 20))

            print(f"\n{Fore.MAGENTA}Cycle Complete. Resting 5 mins...")
            await asyncio.sleep(300)

        except Exception as e:
            print(f"{Fore.RED}Critical Drop: {e}. Restarting in 60s...")
            if browser: 
                try: browser.stop()
                except: pass
            browser = None
            await asyncio.sleep(60)

if __name__ == "__main__":
    try:
        asyncio.run(main_loop())
    except KeyboardInterrupt:
        print("Scraper stopped.")