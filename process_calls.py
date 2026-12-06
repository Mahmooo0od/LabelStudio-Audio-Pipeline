import glob
import json
import os
import subprocess
from urllib.parse import unquote

BASE_DIR = os.path.expanduser("~/label-studio-data")
EXPORT_DIR = os.path.join(BASE_DIR, "export")
MEDIA_DIR = os.path.join(BASE_DIR, "media")
PIPELINE_DIR = os.path.expanduser("~/callcenter-pipeline")
WAV_DIR = os.path.join(PIPELINE_DIR, "audio_wav")
OUTPUT_JSONL = os.path.join(PIPELINE_DIR, "egyptian_callcenter_v1.jsonl")

MIN_DURATION_SEC = 10.0

os.makedirs(WAV_DIR, exist_ok=True)

json_files = [
    p for p in glob.glob(os.path.join(EXPORT_DIR, "*.json"))
    if not p.endswith("-info.json")
]
json_files = sorted(json_files, key=os.path.getmtime)

if not json_files:
    raise FileNotFoundError(f"لم يتم العثور على ملف تصدير JSON داخل {EXPORT_DIR}")

latest_export = json_files[-1]
print(f"جاري قراءة ملف التصدير: {latest_export}")

with open(latest_export, "r", encoding="utf-8") as f:
    raw_data = json.load(f)


def resolve_audio_path(audio_field: str) -> str | None:
    clean_name = os.path.basename(unquote(audio_field or ""))
    if not clean_name:
        return None
    for root, _, files in os.walk(MEDIA_DIR):
        if clean_name in files:
            return os.path.join(root, clean_name)
    return None


def convert_to_wav_16k(src_path: str, dst_wav_path: str) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-i", src_path,
        "-ac", "1",
        "-ar", "16000",
        dst_wav_path,
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)


def get_audio_meta(wav_path: str) -> tuple[float | None, int | None, int | None]:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,channels:format=duration",
        "-of", "json",
        wav_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(res.stdout)
    streams = info.get("streams", [])
    fmt = info.get("format", {})

    duration = round(float(fmt["duration"]), 2) if fmt.get("duration") else None
    sample_rate = int(streams[0]["sample_rate"]) if streams and streams[0].get("sample_rate") else None
    channels = int(streams[0]["channels"]) if streams and streams[0].get("channels") else None
    return duration, sample_rate, channels


def validate_record(rec: dict) -> tuple[bool, str]:
    if not rec.get("duration_sec") or rec["duration_sec"] < MIN_DURATION_SEC:
        return False, f"المدة أقل من {MIN_DURATION_SEC} ثوانٍ ({rec.get('duration_sec')})"
    if not rec.get("transcription") or not str(rec["transcription"]).strip():
        return False, "التفريغ النصي فارغ"
    for field in ["domain", "intent", "sentiment"]:
        if not rec.get(field):
            return False, f"الحقل الإلزامي مفقود: {field}"
    return True, "OK"


accepted_records = []
rejected_count = 0

for idx, item in enumerate(raw_data, start=1):
    if not isinstance(item, dict):
        continue

    data_obj = item.get("data") if isinstance(item.get("data"), dict) else {}
    audio_url = data_obj.get("audio", "")
    local_audio_path = resolve_audio_path(audio_url)

    call_id = f"eg_cc_{item.get('id', idx):04d}"
    wav_filename = f"{call_id}.wav"
    wav_path = os.path.join(WAV_DIR, wav_filename)

    duration, sample_rate, channels = None, None, None
    if local_audio_path and os.path.exists(local_audio_path):
        try:
            convert_to_wav_16k(local_audio_path, wav_path)
            duration, sample_rate, channels = get_audio_meta(wav_path)
        except subprocess.CalledProcessError as e:
            print(f"[مرفوض] {call_id}: فشل تحويل أو قراءة الصوت ({e})")
            rejected_count += 1
            continue
    else:
        print(f"[مرفوض] {call_id}: الملف الصوتي غير موجود")
        rejected_count += 1
        continue

    record = {
        "call_id": call_id,
        "audio_file": f"audio/{wav_filename}",
        "duration_sec": duration,
        "sample_rate": sample_rate,
        "channels": channels,
        "language": "ar-EG",
        "code_switching": True,
        "transcription": None,
        "domain": None,
        "intent": None,
        "sentiment": None,
    }

    annotations = item.get("annotations", [])
    if annotations and isinstance(annotations[0], dict):
        for res in annotations[0].get("result", []):
            if not isinstance(res, dict):
                continue
            field_name = res.get("from_name")
            val = res.get("value") if isinstance(res.get("value"), dict) else {}
            if field_name == "transcription":
                texts = val.get("text", [])
                if texts:
                    record["transcription"] = str(texts[0]).strip()
            elif field_name in ["domain", "intent", "sentiment"]:
                choices = val.get("choices", [])
                if choices:
                    record[field_name] = choices[0]

    is_valid, reason = validate_record(record)
    if is_valid:
        accepted_records.append(record)
        print(f"[مقبول] {call_id} ({duration}s, {sample_rate}Hz)")
    else:
        rejected_count += 1
        print(f"[مرفوض] {call_id}: {reason}")

with open(OUTPUT_JSONL, "w", encoding="utf-8") as out:
    for rec in accepted_records:
        out.write(json.dumps(rec, ensure_ascii=False) + "\n")

print(f"انتهى التنفيذ — المقبول: {len(accepted_records)} | المرفوض: {rejected_count}")
print(f"ملف المخرجات: {OUTPUT_JSONL}")
