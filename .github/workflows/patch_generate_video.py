import ast
import re
from pathlib import Path

path = Path("generate_video.py")
src = path.read_text(encoding="utf-8")
s = src


def rep(label, old, new, regex=False):
    global s
    found = len(re.findall(old, s, flags=re.M)) if regex else s.count(old)
    if found == 0:
        print("PATCH SKIP (not found):", label)
        return
    if regex:
        s = re.sub(old, lambda m: new, s, count=1, flags=re.M)
    else:
        s = s.replace(old, new)
    print("PATCH OK:", label)


HELPER = '''# --- patched: Qwen3 thinking off / gTTS retry ---
_orig_post = requests.post
def _post(url, *a, **kw):
    j = kw.get("json")
    if "11434/api/generate" in str(url) and isinstance(j, dict):
        j.setdefault("think", False)
    return _orig_post(url, *a, **kw)
requests.post = _post

from gtts import gTTS as _GTTS
_orig_save = _GTTS.save
def _save(self, savefile):
    for k in range(4):
        try:
            return _orig_save(self, savefile)
        except Exception as e:
            if k == 3:
                raise
            print("TTS RETRY:", k + 1, str(e)[:100])
            time.sleep(5 * (k + 1))
_GTTS.save = _save
# --- end patch ---

'''

rep("model default", '"qwen2.5:3b"', '"qwen3:4b"')
rep("think off + tts retry", "ROOT = Path.cwd()\n", HELPER + "ROOT = Path.cwd()\n")
rep(
    "strip think tags",
    'def clean_text(s):\n    s = str(s or "")\n',
    'def clean_text(s):\n    s = str(s or "")\n'
    '    s = re.sub(r"(?is)<think>.*?</think>", "", s)\n',
)
rep(
    "skip paper search when article exists",
    r"^if True:$",
    "if not article_body and not rss_summary_context and not plan_source_summary:",
    regex=True,
)
rep("voice speed", "SPEED = 1.50", "SPEED = 1.20")

try:
    ast.parse(s)
except SyntaxError as e:
    print("PATCH ABORTED (syntax error), original kept:", e)
else:
    path.write_text(s, encoding="utf-8")
    print("PATCH WRITTEN")
