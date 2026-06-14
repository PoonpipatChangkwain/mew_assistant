# Operations Summary — Mew Assistant (มิว)

**Deploy decision**: B — Save artifacts only (local CLI personal tool). No server/cloud deployment. Run on the user's machine.

## Run (local)

```powershell
# 1) เปิด venv และติดตั้ง deps
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2) ตั้งค่า
copy .env.example .env
#    แก้ .env → ใส่ OLLAMA_API_KEY จาก https://ollama.com (Settings → API keys)

# 3) รัน
python main.py        # หรือ .\.venv\Scripts\python.exe main.py
```

คำสั่งในแชท: `/help` `/reset` `/memory` `/exit`

## Observability (local — no central service)
- **Logs**: `mew_sandbox/mew.log` (structured, มี secret redaction) — ปรับระดับด้วย `MEW_LOG_LEVEL=DEBUG`
- **Traces**: ทุกเทิร์นที่มีการเรียก tool บันทึกเป็น JSON ที่ `mew_sandbox/traces/trace-XXXX.json` (inspect ได้: thought → tool_call → observation ทีละขั้น) — นี่คือ shared artifact ของ §4
- **Memory**: `mew_sandbox/USER.md` (facts) + `mew_sandbox/memories.json` (fallback) หรือ Mem0 store ถ้าเปิดใช้

## Health check
```powershell
.\.venv\Scripts\python.exe -m pytest -q          # 55 tests ควรผ่านหมด
.\.venv\Scripts\python.exe -c "from mew.cli.chat import build_agent; from mew.config import load_config; build_agent(load_config()); print('OK')"
```

## Recovery / Troubleshooting
| อาการ | สาเหตุ/วิธีแก้ |
|---|---|
| `OLLAMA_API_KEY` ว่าง / ตอบไม่ได้ | ใส่ key ใน `.env` |
| โมเดลไม่รองรับ tool-calling | เปลี่ยน `MEW_MODEL` ใน `.env` (เช่น `gpt-oss:120b`) |
| Mem0 ขึ้น fallback เป็น JSON | ต้องมี Ollama local + `pip install mem0ai` + `ollama pull nomic-embed-text` (ดู `MEW_EMBED_HOST`) |
| มิวรันคำสั่งอันตราย | denylist บล็อกให้ + ทุกคำสั่ง shell/write ต้อง confirm ก่อน; ทุกอย่างอยู่ใน `mew_sandbox/` |
| อยากรีเซ็ตความจำ | ลบไฟล์ใน `mew_sandbox/` (USER.md / memories.json / traces) |

## Optional packaging (ถ้าต้องการภายหลัง)
- `.exe`: `pip install pyinstaller; pyinstaller --onefile main.py`
- แชร์เป็น package: เพิ่ม `pyproject.toml` แล้ว `pip install -e .`

## Status
- Artifacts saved; deployment deferred at user's request (local personal tool).
- 55 tests pass · LLM-as-Judge 80/100 PASS · Security Baseline enforced.
