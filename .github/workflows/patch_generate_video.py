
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


# 4. 日本語音声をKokoroに置換
kokoro_marker = "# --- PATCH: KOKORO TTS ---"

if kokoro_marker not in s:
    start = s.find("# 6. 日本語音声を生成")

    if start < 0:
        raise RuntimeError(
            "日本語音声生成ブロックが見つかりません"
        )

    end = s.find(
        "# 音声を15%速くする",
        start
    )

    if end < 0:
        raise RuntimeError(
            "音声速度調整ブロックが見つかりません"
        )

    kokoro_block = r'''# --- PATCH: KOKORO TTS ---

import soundfile as sf
from misaki import ja
from kokoro_onnx import Kokoro

MODEL_DIR = ROOT / "models" / "kokoro"

MODEL_PATH = (
    MODEL_DIR / "kokoro-v1.0.int8.onnx"
)

VOICES_PATH = (
    MODEL_DIR / "voices-v1.0.bin"
)

if not MODEL_PATH.exists():
    raise RuntimeError(
        "Kokoroモデルが見つかりません"
    )

if not VOICES_PATH.exists():
    raise RuntimeError(
        "Kokoro音声データが見つかりません"
    )

print("KOKORO MODEL LOADING")

kokoro = Kokoro(
    str(MODEL_PATH),
    str(VOICES_PATH)
)

kokoro_g2p = ja.JAG2P()

print("KOKORO MODEL LOADED")
print("KOKORO VOICE: jf_alpha")

sentences = re.split(
    r"(?<=[。！？!?])\s*",
    script
)

sentences = [
    sentence.strip()
    for sentence in sentences
    if sentence.strip()
]

if not sentences:
    raise RuntimeError(
        "音声用の文章がありません"
    )

audio_dir = WORK / "audio_parts"

audio_dir.mkdir(
    exist_ok=True
)

concat_file = WORK / "audio_list.txt"

timings = []
current_time = 0.0
audio_files = []

for i, sentence in enumerate(sentences):

    part = (
        audio_dir
        / f"part_{i:03d}.wav"
    )

    print(
        f"KOKORO TTS: {i + 1}/{len(sentences)}"
    )

    try:
        phonemes, _ = kokoro_g2p(sentence)

        phonemes = str(phonemes).strip()

        if not phonemes:
            raise RuntimeError(
                "音素変換結果が空です"
            )

        samples, sample_rate = kokoro.create(
            phonemes,
            voice="jf_alpha",
            speed=1.0,
            is_phonemes=True
        )

        sf.write(
            str(part),
            samples,
            sample_rate,
            subtype="PCM_16"
        )

    except Exception as e:
        raise RuntimeError(
            "Kokoro音声生成に失敗しました。"
            f"文番号={i + 1}, エラー={e}"
        ) from e

    if (
        not part.exists()
        or part.stat().st_size < 1000
    ):
        raise RuntimeError(
            f"Kokoro音声ファイルが不正です: {i}"
        )

    probe = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(part)
        ],
        check=True,
        capture_output=True,
        text=True
    )

    duration = float(
        probe.stdout.strip()
    )

    timings.append(
        (
            current_time,
            current_time + duration,
            sentence
        )
    )

    current_time += duration
    audio_files.append(part)

with concat_file.open(
    "w",
    encoding="utf-8"
) as f:

    for part in audio_files:

        safe = (
            str(part.resolve())
            .replace("'", "'\\''")
        )

        f.write(
            f"file '{safe}'\n"
        )

run([
    "ffmpeg", "-y",
    "-f", "concat",
    "-safe", "0",
    "-i", str(concat_file),
    "-c:a", "libmp3lame",
    "-q:a", "3",
    str(AUDIO_FILE)
])

print("KOKORO TTS COMPLETE")
print("KOKORO SENTENCES:", len(sentences))

'''

    s = (
        s[:start]
        + kokoro_block
        + s[end:]
    )

    print("PATCH OK: Kokoro Japanese TTS")

else:
    print("PATCH SKIP: Kokoro already patched")

# 4. 構文検査して保存
ast.parse(s)
path.write_text(s, encoding="utf-8")

print("PATCH WRITTEN")
print("PATCH CHECK: Python syntax OK")
