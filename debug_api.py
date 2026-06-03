import os
import requests
import json
from dotenv import load_dotenv

# Load Env
if not os.getenv("GEMINI_API_KEY"):
    load_dotenv("d:/RedditStealth/.env")

KEY = os.getenv("GEMINI_API_KEY")

if not KEY:
    print("❌ NO API KEY FOUND")
    exit()

print(f"🔑 Key found: {KEY[:5]}...{KEY[-4:]}")

# Check 1: List Models (v1beta)
print("\n--- Listing Models (v1beta) ---")
url = f"https://generativelanguage.googleapis.com/v1beta/models?key={KEY}"
try:
    resp = requests.get(url, timeout=10)
    print(f"Status: {resp.status_code}")
    if resp.status_code == 200:
        data = resp.json()
        if 'models' in data:
            for m in data['models']:
                # Filter for generateContent support
                if 'generateContent' in m.get('supportedGenerationMethods', []):
                    print(f"✅ {m['name']}")
        else:
            print("⚠️ No 'models' field in response.")
            print(data)
    else:
        print(f"❌ Error: {resp.text}")
except Exception as e:
    print(f"Request Failed: {e}")

# Check 2: Raw Generate Test (gemini-1.5-flash)
print("\n--- Raw Generate Test (gemini-1.5-flash) ---")
url_gen = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={KEY}"
payload = {"contents": [{"parts": [{"text": "Hello"}]}]}
try:
    resp = requests.post(url_gen, json=payload, headers={"Content-Type": "application/json"}, timeout=10)
    print(f"Status: {resp.status_code}")
    if resp.status_code == 200:
        print("✅ Generation SUCCESS")
        print(resp.text[:100])
    else:
        print(f"❌ Generation FAILED: {resp.text[:200]}")
except Exception as e:
    print(f"Request Failed: {e}")
