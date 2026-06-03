from google import genai
import os
from dotenv import load_dotenv

if not os.getenv("GEMINI_API_KEY"):
    load_dotenv("d:/RedditStealth/.env")

api_key = os.getenv("GEMINI_API_KEY")

CANDIDATES = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-exp",
    "gemini-1.5-flash", 
    "gemini-1.5-flash-latest",
    "gemini-1.5-pro",
    "gemini-pro"
]

if not api_key:
    print("❌ API Key not found!")
else:
    print(f"Testing models with API Key...")
    client = genai.Client(api_key=api_key)
    
    for model_id in CANDIDATES:
        print(f"\nTrying: {model_id}...", end=" ")
        try:
            response = client.models.generate_content(
                model=model_id,
                contents="Say hello"
            )
            print(f"✅ SUCCESS! Response: {response.text[:20]}...")
        except Exception as e:
            print(f"❌ FAILED: {str(e)[:100]}")
