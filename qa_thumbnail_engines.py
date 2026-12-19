import os
import sys
import time
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

def test_thumbnail_engines():
    print("==================================================")
    print("      Thumbnail Engine QA Test Suite")
    print("==================================================\n")
    
    print("1. Testing ChatGPT Engine Initialization...")
    try:
        from core.chatgpt_thumbnail import get_chatgpt_generator
        chatgpt_gen = get_chatgpt_generator(headless=True)
        chatgpt_gen._ensure_browser()
        print("   [OK] Playwright Chromium launched successfully.")
        chatgpt_gen._navigate_to_chatgpt()
        is_logged_in = chatgpt_gen._is_logged_in()
        print(f"   [OK] Navigation to ChatGPT successful. Logged in: {is_logged_in}")
        chatgpt_gen.close()
    except Exception as e:
        print(f"   [FAIL] ChatGPT Engine Failed: {e}")

    print("\n2. Testing Google Gemini Engine Initialization...")
    try:
        from core.gemini_thumbnail import get_gemini_generator
        gemini_gen = get_gemini_generator(headless=True)
        gemini_gen._ensure_browser()
        print("   [OK] Playwright Chromium launched successfully.")
        gemini_gen._navigate_to_gemini()
        is_logged_in = gemini_gen._is_logged_in()
        print(f"   [OK] Navigation to Gemini successful. Logged in: {is_logged_in}")
        gemini_gen.close()
    except Exception as e:
        print(f"   [FAIL] Gemini Engine Failed: {e}")

    print("\n==================================================")
    print("      QA Test Completed")
    print("==================================================")

if __name__ == "__main__":
    test_thumbnail_engines()
