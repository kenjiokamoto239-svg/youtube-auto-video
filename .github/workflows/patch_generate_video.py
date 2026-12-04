
import ast
import re
import time
from pathlib import Path

path = Path("generate_video.py")

if not path.exists():
    raise RuntimeError("generate_video.py が見つかりません")

src = path.read_text(encoding="utf-8")
s = src

# -----------------------------------------
# 1. Qwen3の思考出力をオフにする
# -----------------------------------------

marker = "# --- PATCH: QWEN THINK OFF ---"

if marker not in s:
    pattern = r"(?m)^(?P<indent>[ \t]*)import feedparser[ \t]*\n"
    matches = list(re.finditer(pattern, s))

    if len(matches) != 1:
        raise RuntimeError(
            "import feedparser の位置を特定できません。変更せず終了します"
        )

    insert = '''
# --- PATCH: QWEN THINK OFF ---
from gtts import gTTS as _PatchGTTS

_original_requests_post = requests.post

def _patched_requests_post(url, *args, **kwargs):
    payload = kwargs.get("json")

    if (
        "11434/api/generate" in str(url)
        and isinstance(payload, dict)
    ):
        payload = dict(payload)
        payload["think"] = False
        kwargs["json"] = payload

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

    print("PATCH OK: Qwen3 thinking off and gTTS retry")
else:
    print("PATCH SKIP: Qwen3 and gTTS already patched")


# -----------------------------------------
# 2. 台本からthinkタグを除去
# -----------------------------------------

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
        raise RuntimeError(
            "clean_text の修正位置を特定できません。変更せず終了します"
        )

    print("PATCH OK: remove think tags")
else:
    print("PATCH SKIP: think tag removal already exists")


# -----------------------------------------
# 3. 音声速度を1.20倍に変更
# -----------------------------------------

speed_pattern = r"(?m)^([ \t]*)SPEED = 1\.50[ \t]*$"
s, speed_count = re.subn(
    speed_pattern,
    r"\g<1>SPEED = 1.20",
    s,
    count=1
)

if speed_count == 1:
    print("PATCH OK: voice speed 1.20")
elif "SPEED = 1.20" in s:
    print("PATCH SKIP: voice speed already 1.20")
else:
    raise RuntimeError(
        "SPEED = 1.50 が見つかりません。変更せず終了します"
    )


# -----------------------------------------
# 4. 構文検査してから保存
# -----------------------------------------

try:
    ast.parse(s)
except SyntaxError as error:
    raise RuntimeError(
        "構文検査に失敗。元のファイルは変更していません"
    ) from error

path.write_text(s, encoding="utf-8")

print("PATCH WRITTEN: generate_video.py")
print("PATCH CHECK: Python syntax OK")
