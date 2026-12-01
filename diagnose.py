"""Run:  python diagnose.py
Checks your API key and connection step by step and tells you exactly what's wrong. Never prints the key."""
import os
import socket
import sys

print("Python:", sys.executable)
try:
    from dotenv import dotenv_values, load_dotenv
except ImportError:
    sys.exit("FIX: packages missing. Run:  python -m pip install -r requirements.txt")

# 1. The .env file
if not os.path.exists(".env"):
    found = [f for f in os.listdir(".") if f.lower().startswith(".env") or f.lower().endswith(".env.txt")]
    sys.exit(f"FIX: no .env file in {os.getcwd()}. Files that look similar: {found or 'none'}. "
             "Create it with:  notepad .env  and put ANTHROPIC_API_KEY=sk-ant-... on one line.")
raw = dotenv_values(".env").get("ANTHROPIC_API_KEY")
if not raw:
    sys.exit("FIX: .env exists but has no ANTHROPIC_API_KEY line. Open it with  notepad .env")
key = raw.strip().strip('"').strip("'").strip()
print(f"Key in .env: length {len(raw)}, starts with sk-ant-: {key.startswith('sk-ant-')}")
if raw != key:
    print("PROBLEM FOUND: the key has extra spaces or quotes around it. The app now strips them automatically,")
    print("               but clean it anyway: notepad .env  ->  ANTHROPIC_API_KEY=sk-ant-...  (no quotes, no spaces)")
if not key.startswith("sk-ant-") or len(key) < 90 or "..." in key:
    sys.exit("FIX: that doesn't look like a full key (too short, a placeholder, or the wrong text). "
             "Create a new key at console.anthropic.com and paste it again.")

# 2. Something else overriding it?
for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "HTTPS_PROXY", "HTTP_PROXY"):
    if os.environ.get(v):
        print(f"NOTE: {v} is set in Windows itself. It can override .env. "
              f"Clear it for this window with:  $env:{v}=\"\"")

# 3. Can this computer reach Anthropic?
try:
    socket.create_connection(("api.anthropic.com", 443), timeout=10).close()
    print("Network: api.anthropic.com is reachable")
except OSError as e:
    sys.exit(f"FIX: can't reach api.anthropic.com ({e}). Check Wi-Fi, turn off any VPN, or try your phone's hotspot.")

# 4. A real tiny call (costs a fraction of a cent)
import anthropic
try:
    r = anthropic.Anthropic(api_key=key).messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6"), max_tokens=5,
        messages=[{"role": "user", "content": "say ok"}])
    print("Claude says:", r.content[0].text, "\nALL GOOD: run  python compare.py")
except anthropic.AuthenticationError:
    print("FIX: Anthropic rejected the key. It was revoked, disabled, or mistyped. Create a new one in the console.")
except anthropic.PermissionDeniedError as e:
    print("FIX: the key isn't allowed to do this (workspace or permissions):", e)
except anthropic.BadRequestError as e:
    msg = str(e)
    print("FIX: out of credit in this key's workspace. Add credit, or raise the workspace spend limit."
          if "credit" in msg.lower() else f"FIX: request rejected: {msg}")
except anthropic.APIConnectionError as e:
    cause = e.__cause__
    while cause is not None and cause.__cause__ is not None:
        cause = cause.__cause__
    print("Connection failed. Underlying cause:", type(cause).__name__ if cause else "?", "-", cause)
    if cause and ("certificate" in str(cause).lower() or "ssl" in str(cause).lower()):
        print("FIX: antivirus or the network is intercepting HTTPS. Turn off HTTPS/web scanning, or use your phone's hotspot.")
    elif cause and "header" in str(cause).lower():
        print("FIX: the key contains a space, quote or line break. Re-type the .env line cleanly.")
    else:
        print("FIX: try your phone's hotspot, turn off any VPN, then run this again.")
