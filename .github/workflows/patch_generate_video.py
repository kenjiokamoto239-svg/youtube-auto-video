
import ast
import re
import time
from pathlib import Path

path = Path("generate_video.py")

if not path.exists():
    raise RuntimeError("generate_video.py が見つかりません")

s = path.read_text(encoding="utf-8")

# 1. Qwen3の思考出力オフとgTTS再試行
marker = "# --- PATCH: QWEN THINK OFF ---"

if marker not in s:
    pattern = r"(?m)^(?P<indent>[ \t]*)import feedparser[ \t]*\n"
    matches = list(re.finditer(pattern, s))

    if not matches:
        raise RuntimeError("import feedparser が見つかりません")

    insert = '''
# --- PATCH: QWEN THINK OFF ---
from gtts import gTTS as _PatchGTTS

_original_requests_post = requests.post

def _patched_requests_post(url, *args, **kwargs):
    is_ollama = (
        "127.0.0.1:11434" in str(url)
        or "localhost:11434" in str(url)
    )

    if is_ollama and "/api/generate" in str(url):
        payload = kwargs.get("json")

        if isinstance(payload, dict):
            payload = dict(payload)
            payload["think"] = False
            kwargs["json"] = payload

        # Ollamaの接続待ちと生成応答待ちを分離
        # 接続タイムアウト：15秒
        # AI生成応答タイムアウト：900秒
        kwargs["timeout"] = (15, 900)

        print(
            "OLLAMA REQUEST TIMEOUT:",
            "CONNECT=15s",
            "READ=900s"
        )

    return _original_requests_post(url, *args, **kwargs)

requests.post = _patched_requests_post

# --- PATCH: GTTS RETRY ---
_original_gtts_save = _PatchGTTS.save

def _patched_gtts_save(self, savefile):
    for attempt in range(4):
        try:
            return _original_gtts_save(self, savefile)
        except Exception as error:
            try:
                Path(savefile).unlink(missing_ok=True)
            except Exception:
                pass

            if attempt == 3:
                raise

            wait = 5 * (attempt + 1)
            print(
                "GTTS RETRY:",
                attempt + 1,
                "/ 3",
                str(error)[:150],
                "WAIT:",
                wait
            )
            time.sleep(wait)

_PatchGTTS.save = _patched_gtts_save
# --- PATCH END ---
'''
    match = matches[0]
    s = s[:match.end()] + insert + s[match.end():]
    print("PATCH OK: Qwen3 and gTTS")
else:
    print("PATCH SKIP: Qwen3 and gTTS already patched")


# 2. thinkタグ除去
if 're.sub(r"(?is)<think>.*?</think>", "", s)' not in s:
    pattern = (
        r'(?m)^(?P<indent>[ \t]*)def clean_text\(s\):\n'
        r'(?P=indent)[ \t]+s = str\(s or ""\)\n'
    )

    replacement = (
        lambda m:
        m.group(0)
        + m.group("indent")
        + '    s = re.sub(r"(?is)<think>.*?</think>", "", s)\n'
    )

    s, count = re.subn(pattern, replacement, s, count=1)

    if count != 1:
        raise RuntimeError("clean_text の修正位置が見つかりません")

    print("PATCH OK: remove think tags")
else:
    print("PATCH SKIP: think tags already removed")


# 3. 音声速度を1.20倍にする
speed_pattern = r"(?m)^([ \t]*)SPEED = 1\.50[ \t]*$"

s, count = re.subn(
    speed_pattern,
    r"\g<1>SPEED = 1.20",
    s,
    count=1
)

if count == 1:
    print("PATCH OK: voice speed 1.20")
elif "SPEED = 1.20" in s:
    print("PATCH SKIP: voice speed already 1.20")
else:
    raise RuntimeError("音声速度の変更位置が見つかりません")


# 4. 構文検査して保存
ast.parse(s)
path.write_text(s, encoding="utf-8")

print("PATCH WRITTEN")
print("PATCH CHECK: Python syntax OK")
