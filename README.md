# มิว (Mew) — Personal AI Assistant 🌸

ผู้ช่วยส่วนตัวสไตล์ Jarvis — ไม่ใช่แค่แชทบอท แต่เป็น **agent** ที่
**วางแผน → ลงมือทำ → สังเกตผล → ซ่อม** ผ่านสถาปัตยกรรม **harness 3 ชั้น**

มิวเป็นเด็กผู้หญิงอายุ 18 ปี เป็นกันเอง ขี้เล่น พูดไทยเป็นหลัก (สลับอังกฤษเมื่อผู้ใช้ใช้อังกฤษ)

> พัฒนาผ่านกระบวนการ **AI-DLC** — requirements / plans / audit trail อยู่ใน [`aidlc-docs/`](aidlc-docs/)
> โดยอ้างอิง requirement ID (`FR-*`, `SECURITY-*`, `DD-*`, `NFR-*`) ในคอมเมนต์ของโค้ด

---

## ความสามารถเด่น

- 🧠 **Agent loop จริง** — เรียกเครื่องมือ (เชลล์ / อ่าน-เขียนไฟล์ / คำนวณ / เวลา) วนจนได้คำตอบ พร้อม **bounded repair** (ลองซ่อมเองแบบจำกัดครั้ง แล้วค่อยถามผู้ใช้)
- 🔌 **3 backend สลับได้** — Ollama Cloud/Local · Google Gemini · Alibaba Qwen เลือกตอนเปิดโปรแกรมผ่าน model picker
- 💾 **ความจำระยะยาวที่ "ฉลาด"** — Mem0 ในตัว (bge-m3 + Qdrant) + **semantic upsert**: เทียบ fact ใหม่กับของเก่า แล้ว *เขียนทับ* อันที่เปลี่ยนไป / ทิ้งข้อมูลขยะ แทนที่จะกองสะสม
- 🔒 **ปลอดภัยโดยออกแบบ** — ทำงานใน sandbox, ขออนุญาตก่อนรันคำสั่งที่เปลี่ยนสถานะ, denylist บล็อกคำสั่งอันตราย, ไม่ log คีย์
- 📜 **ทุก turn เป็น artifact** — บันทึก trace เป็น JSON ตรวจย้อนหลังได้

---

## สถาปัตยกรรม Harness

| ชั้น | โฟลเดอร์ | ทำอะไร |
|---|---|---|
| **§2 Interface** | [`mew/harness/`](mew/harness/) | แปลง output ของโมเดลเป็น typed structure (`Thought`, `ToolCall`, `Action`, `Observation`) + `Environment` เป็น **ประตูเดียว** สู่ tools (denylist → confirm → run → `Observation`, ไม่ raise) |
| **§3 Mechanisms** | [`mew/mechanisms/`](mew/mechanisms/) | agent loop (plan/act/observe), bounded repair, memory (Mem0 + semantic upsert + `USER.md`) |
| **§4 Scaling** | [`mew/scaling/`](mew/scaling/) | trace store + workflow scaffold — ทำ run ให้เป็น *shared artifact* รองรับ multi-agent ในอนาคต |
| backbone | [`mew/llm/`](mew/llm/) | client เชื่อม Ollama / Gemini / Alibaba (streaming + tool calling) หลังอินเทอร์เฟซเดียว |
| tools | [`mew/tools/`](mew/tools/) | registry + `shell` / `read_file` / `write_file` / `list_dir` / `now` / `calc` + memory tools + sandbox + permission guard |
| UI | [`mew/cli/`](mew/cli/) | REPL chat + model picker |

จุดประกอบทุกอย่างเข้าด้วยกัน (composition root) อยู่ที่ [`mew/cli/chat.py`](mew/cli/chat.py) `build_agent()`

---

## เริ่มต้นใช้งาน

### 1. ติดตั้ง (Python 3.12)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> ต้องการ reproduce environment แบบเป๊ะ ใช้ [`requirements-lock.txt`](requirements-lock.txt) แทน

### 2. ตั้งค่า

```powershell
copy .env.example .env
```

แก้ `.env` แล้วใส่คีย์อย่างน้อย 1 provider:

| Provider | คีย์ที่ต้องตั้ง | เอามาจาก |
|---|---|---|
| Ollama (ค่าเริ่มต้น) | `OLLAMA_API_KEY` | <https://ollama.com> |
| Google Gemini | `GEMINI_API_KEY` | Google AI Studio |
| Alibaba Qwen | `ALIBABA_API_KEY` | Alibaba Cloud Model Studio |

**ความจำแบบ Mem0** ใช้ embedder `bge-m3` บน Ollama เครื่องตัวเอง — ดึงครั้งเดียว:

```powershell
ollama pull bge-m3
```

(ถ้า Mem0 เริ่มไม่ได้ มิวจะ fallback เป็น JSON store อัตโนมัติ → มีความจำเสมอ)

### 3. รัน

```powershell
python main.py
```

ตอนเปิดจะให้เลือก **สมองหลัก** + **โมเดลช่วยจัดการความจำ** ของ session นั้น

---

## คำสั่งในแชท

| คำสั่ง | ทำอะไร |
|---|---|
| `/help` | ดูคำสั่งทั้งหมด |
| `/reset` | ล้างบทสนทนาปัจจุบัน |
| `/memory` | ดูความจำที่มิวเก็บไว้ |
| `/memory clean` | กวาดความจำทั้งคลังครั้งเดียว — ลบขยะ / ยุบของซ้ำ / เขียนทับ fact ที่ขัดแย้ง |
| `/exit` | ออกจากโปรแกรม |

---

## ความจำ (Memory · DD-1)

มิวมีความจำ 2 ส่วน:

- **Mem0** (long-term store) — รันในโปรเซสเดียว: embedder `bge-m3` บน Ollama เครื่องตัวเอง + Qdrant แบบฝัง (โฟลเดอร์ในเครื่อง ไม่ต้องรัน server) งานเขียนคิวไว้ทำเบื้องหลัง — **แชทไม่เคยรอความจำ**
- **`USER.md`** — ไฟล์ข้อมูลผู้ใช้ที่นิ่ง อ่านทุกเทิร์นเข้า system prompt มิวแก้ผ่านเครื่องมือ `edit_user_md` / `append_user_md` เท่านั้น

### Semantic upsert — กันความจำบวมและขัดแย้ง

ค่าเริ่มต้น (`MEW_MEM0_SMART_UPSERT=true`) ทุกครั้งที่จะจำอะไร มิวจะ:

1. ค้นความจำเดิมที่ใกล้เคียงที่สุด (ด้วย embedding score)
2. ให้ LLM ตัดสิน 1 ใน 4 — **skip** (ขยะ/ไม่ใช่ fact) · **noop** (รู้แล้ว) · **update** (เรื่องเดียวกันแต่เปลี่ยน → *เขียนทับ*) · **add** (เรื่องใหม่)

ผลคือคลังความจำไม่กองข้อมูลซ้ำหรือ fact ที่ขัดแย้งกันเอง ปิดได้ด้วย `MEW_MEM0_SMART_UPSERT=false` (กลับไปเก็บดิบ + ค้นด้วย embeddings ล้วน ไม่มีค่า LLM)

---

## ความปลอดภัย

มิวรันคำสั่งเชลล์และเขียนไฟล์ได้ จึงมี 3 ชั้นกัน (ทุกอย่างผ่าน `Environment.execute` เท่านั้น):

1. **Sandbox jail** — ทุก path ผ่าน `Sandbox.resolve()` ที่ **fail closed** เมื่อเจอ `..` หรือ path หลุดออกนอก `mew_sandbox/`
2. **Denylist** — บล็อกคำสั่งทำลายล้าง ครอบคลุมทั้ง POSIX และ Windows PowerShell/cmd (`rm -rf`, fork bomb, `Remove-Item -Recurse -Force`, `Format-Volume`, …)
3. **Confirm-before-run** — เครื่องมือที่เปลี่ยนสถานะ (`shell`, `write_file`) ขออนุญาตก่อนเสมอ — ไม่มีฟังก์ชัน confirm → ปฏิเสธ (fail closed)

นอกจากนี้: คีย์อ่านจาก `.env`/env เท่านั้น (ไม่ฮาร์ดโค้ด) · มี redacting filter กันคีย์หลุด log · ข้อความ error ถึงผู้ใช้เป็นแบบทั่วไป รายละเอียดไปที่ log

---

## ตั้งค่าเพิ่มเติม (`.env`)

ค่าหลักที่ปรับได้ (ดูทั้งหมดใน [`.env.example`](.env.example)):

| ตัวแปร | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `MEW_MAX_STEPS` | `8` | จำนวนรอบ plan/act/observe สูงสุดต่อเทิร์น |
| `MEW_MAX_REPAIR` | `2` | จำนวนครั้งซ่อม tool ที่ล้มเหลวก่อนถามผู้ใช้ |
| `MEW_REQUIRE_CONFIRMATION` | `true` | ต้อง confirm ก่อนรันเครื่องมือที่เปลี่ยนสถานะ |
| `MEW_MEM0_SMART_UPSERT` | `true` | เปิด semantic upsert (เทียบ/เขียนทับ/กรองขยะ) |
| `MEW_MEM0_INFER` | `false` | ใช้ fact-extraction ในตัวของ Mem0 (ถูกข้ามเมื่อ smart upsert เปิด) |

---

## ทดสอบ

```powershell
pytest -q                                                     # ทั้งหมด
pytest tests/test_memory.py                                   # เฉพาะความจำ
pytest tests/test_agent_loop.py::test_direct_answer_no_tools  # ตัวเดียว
```

เทสต์ใช้ `FakeClient` ที่คืน `ChatResult` แบบสคริปต์ไว้ — **ไม่ต่อเน็ต** และรันบน `Sandbox` ชั่วคราว ไม่แตะ `mew_sandbox/` จริง

---

## โครงสร้างโปรเจกต์

```
mew/
 ├─ config.py · logging_setup.py · persona.py
 ├─ llm/         เชื่อม Ollama / Gemini / Alibaba (factory เลือก provider)
 ├─ harness/     §2 typed interface + Environment (ประตูเดียวสู่ tools)
 ├─ tools/       registry + tools + sandbox + permission
 ├─ mechanisms/  §3 agent loop + repair + memory/ (Mem0 + semantic upsert)
 ├─ scaling/     §4 trace + workflow scaffold
 └─ cli/         REPL chat + model picker
main.py          entry point
aidlc-docs/      requirements / plans / audit trail (AI-DLC)
```
