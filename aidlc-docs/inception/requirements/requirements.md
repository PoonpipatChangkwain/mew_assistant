# Requirements — Mew Assistant (มิว)

## 1. Intent Analysis

- **User Request**: สร้าง AI ผู้ช่วยส่วนตัวชื่อ "มิว" แบบ Jarvis ใช้ Ollama Cloud เป็นหลัก เริ่มจาก CLI chat และวางสถาปัตยกรรม **harness 3 ชั้น** (Interface §2 / Mechanisms §3 / Scaling §4)
- **Root Requirement (จาก 5-Why)**: ต้องการ **agentic loop ที่เชื่อถือได้ (reliable) และต่อยอดเป็นหลาย agent ได้** โดยมี *"code เป็น interface"* ระหว่างโมเดลกับ environment — ไม่ใช่แค่ chatbot ตอบข้อความ มิวต้อง **plan → act → observe → repair** ในสภาพแวดล้อมจริง (ไฟล์/เชลล์) ได้เอง
- **Request Type**: New Project (Greenfield)
- **Scope**: Multiple Components (harness interface, mechanisms, tools, memory, CLI)
- **Complexity**: Moderate → Complex (agentic loop + tool execution + persistent memory)

## 2. Decisions from Clarification (Q1–Q9)

| # | หัวข้อ | คำตอบ |
|---|---|---|
| Q1 | ขอบเขต v1 | **A** — Interface + Mechanisms เต็ม, Scaling (§4) วางโครง abstraction ไว้รองรับ แต่ยังไม่ทำ multi-agent จริง |
| Q2 | เครื่องมือ v1 | **A, B, D** — รัน shell/PowerShell (มี confirm), อ่าน/เขียนไฟล์, utility (เวลา/วันที่/เครื่องคิดเลข). *ไม่รวม* web search (C) และ Calendar/Drive (E) ใน v1 |
| Q3 | Memory | Mem0 (long-term เกี่ยวกับผู้ใช้) + `USER.md` (facts ค่อนข้างนิ่ง, AI เข้ามาแก้เมื่อ fact อัปเดต) — ทั้งหมดอยู่ใน **sandbox** |
| Q4 | โมเดลหลัก | **D** — `deepseek-v3.1:671b` (ตั้งเป็น default, เปลี่ยนใน `.env` ได้) |
| Q5 | ภาษา | **A** — ไทยเป็นหลัก เข้าใจ/ตอบอังกฤษได้ |
| Q6 | Persona | มิว = เด็กผู้หญิงอายุ 18 ปี เป็นกันเอง ขี้เล่น |
| Q7 | Repair | **A** — auto retry สูงสุด N ครั้ง แล้วถ้ายังไม่ได้ค่อยถามผู้ใช้ |
| Q8 | Security ext | **A** — เปิด Security Baseline (บังคับใช้กฎที่เกี่ยวข้อง) |
| Q9 | PBT ext | **C** — ปิด Property-Based Testing ใน v1 |

## 3. Functional Requirements

### FR-1: Ollama Cloud Connection (LLM backbone)
- เชื่อมต่อ Ollama Cloud (`https://ollama.com`) ด้วย API key จาก `.env` (`OLLAMA_API_KEY`)
- รองรับ chat แบบ **streaming** (ตอบเป็น token ทีละชิ้น) และแบบไม่ stream
- รองรับ **tool/function calling** ของ Ollama (โมเดลขอเรียก tool → harness รัน → ส่งผลกลับ)
- โมเดล default = `deepseek-v3.1:671b`, override ได้ผ่าน `.env` (`MEW_MODEL`)

### FR-2: CLI Chat Interface
- REPL บน terminal: ผู้ใช้พิมพ์ → มิวตอบ (streaming) — แสดงผลด้วย `rich`
- คำสั่งพิเศษ: `/exit`, `/reset` (ล้างบทสนทนา), `/memory` (ดูความจำ), `/help`
- ตอบภาษาไทยเป็นหลัก, persona เด็กผู้หญิง 18 เป็นกันเองขี้เล่น (จาก system prompt)

### FR-3: Harness Interface (§2) — code เป็น interface เชื่อมโมเดล↔environment
- แปลง output ของโมเดลเป็น **structure ที่ executable/inspectable**: `ToolCall`, `Action`, `Observation`, `Thought` (typed objects ไม่ใช่ free text ดิบ)
- มี abstraction กลาง (`Environment`) ที่ tool ทุกตัวลงทะเบียนและถูกเรียกผ่าน interface เดียวกัน
- ทุก action ตรวจสอบได้ (inspect ก่อนรัน) และ log ได้

### FR-4: Harness Mechanisms (§3) — planning, memory, tool use, execution/repair
- **Planning**: แตกงานที่ซับซ้อนเป็นหลายขั้น (agentic loop: plan → act → observe)
- **Tool use**: registry ของ tools — v1 มี `shell`, `read_file`, `write_file`, `list_dir`, `now` (เวลา/วันที่), `calc` (เครื่องคิดเลข)
- **Execution/Repair**: เมื่อ tool ล้มเหลว → retry อัตโนมัติสูงสุด N ครั้ง (config) → ยังไม่ได้ค่อยถามผู้ใช้ (FR จาก Q7)
- **Memory**: 
  - **Mem0** = long-term memory เกี่ยวกับผู้ใช้ (ดึง context ที่เกี่ยวข้องเข้ามาในแต่ละ turn)
  - **`USER.md`** = ไฟล์ facts ผู้ใช้ที่ค่อนข้างนิ่ง — มิวเข้ามาแก้เมื่อมี fact อัปเดต
  - **short-term** = ประวัติบทสนทนาใน session
- **Feedback-driven control**: เก็บผลของแต่ละ action เป็น feedback ป้อนกลับเข้า loop เพื่อปรับขั้นถัดไป

### FR-5: Tool Execution Safety (confirm-before-run)
- ก่อนรัน `shell` หรือ `write_file` → แสดงสิ่งที่จะทำ แล้ว**ขออนุญาตผู้ใช้** (y/n) เว้นแต่ผู้ใช้เปิด auto-approve อย่างชัดเจน
- มี allowlist/denylist พื้นฐานสำหรับคำสั่งอันตราย

### FR-6: Sandbox
- การกระทำต่อไฟล์/เชลล์ของมิว ทำงานภายใน **sandbox directory** (default `./mew_sandbox/`) — memory files (`USER.md`, Mem0 store) ก็อยู่ในนี้
- มิวไม่ควรเขียนนอก sandbox โดยไม่ได้รับอนุญาต

### FR-7: Scaling the Harness (§4) — วางโครงรองรับ (ยังไม่ทำ multi-agent จริงใน v1)
- ออกแบบ abstraction ให้ "code เป็น shared artifact": แยกชั้น `traces` (บันทึก run), `workflows` (ลำดับงาน), `execution state` ให้ serialize/inspect ได้
- เตรียม interface สำหรับหลาย agent มา coordinate ในอนาคต (เช่น shared trace store) — v1 มี single agent แต่โครงไม่บล็อกการขยาย

## 4. Non-Functional Requirements

- **NFR-1 (Config)**: ทุก secret/ตั้งค่าผ่าน `.env` + `.env.example`; ไม่ hardcode API key (SECURITY-12)
- **NFR-2 (Reliability)**: ทุก external call (Ollama, tool, file I/O) มี error handling แบบ **fail-closed**; retry แบบมีขอบเขต (SECURITY-15)
- **NFR-3 (Observability)**: structured logging — ไม่ log API key/secret; เก็บ trace ของ action (SECURITY-03)
- **NFR-4 (Extensibility)**: เพิ่ม tool ใหม่ได้ด้วยการลงทะเบียนใน registry โดยไม่แก้ core loop
- **NFR-5 (Portability)**: ทำงานบน Windows (PowerShell) เป็นหลัก, Python 3.12, venv ที่มีอยู่
- **NFR-6 (Dependencies)**: pin เวอร์ชันใน `requirements.txt` (lock), ใช้แพ็กเกจจาก PyPI ทางการเท่านั้น (SECURITY-10)

## 5. Out of Scope (v1)
- Voice / speech-to-text / text-to-speech (เพิ่มภายหลังได้)
- Web UI
- Web search / browser tools (Q2 ไม่เลือก C)
- Google Calendar / Drive (Q2 ไม่เลือก E)
- Multi-agent coordination จริง (วางโครงไว้แต่ไม่ implement — Q1=A)
- Property-Based Testing (Q9=C)

## 6. Security Compliance Summary (Security Baseline = ENABLED)

| Rule | Status | หมายเหตุ |
|---|---|---|
| SECURITY-01 Encryption at rest/transit | N/A | ไม่มี DB/cloud store; local files. Ollama ผ่าน HTTPS อยู่แล้ว |
| SECURITY-02 Network intermediary logging | N/A | ไม่มี LB/gateway/CDN |
| SECURITY-03 App-level logging | **Applicable** | structured logging, ห้าม log secret |
| SECURITY-04 HTTP security headers | N/A | ไม่ใช่ web app (CLI) |
| SECURITY-05 Input validation | **Applicable** | validate args ของ tool (path, command) |
| SECURITY-06 Least privilege IAM | N/A | ไม่มี cloud IAM |
| SECURITY-07 Network config | N/A | ไม่มี network infra |
| SECURITY-08 App access control | **Applicable (ปรับใช้)** | deny-by-default สำหรับ tool exec (confirm-before-run) |
| SECURITY-09 Hardening / no stack trace to user | **Applicable** | error ที่โชว์ผู้ใช้เป็น generic, ไม่มี default cred |
| SECURITY-10 Supply chain | **Applicable** | pin deps + lock, official registry |
| SECURITY-11 Secure design | **Applicable** | แยก logic ความปลอดภัย (permission guard) เป็นโมดูล, คิด abuse case |
| SECURITY-12 Auth & credentials | **Applicable (ปรับใช้)** | API key ใน `.env` ไม่อยู่ในซอร์ส |
| SECURITY-13 Integrity | **Applicable (เบา)** | ไม่ deserialize ข้อมูลไม่น่าเชื่อถือแบบไม่ validate |
| SECURITY-14 Alerting/monitoring | N/A (เบา) | local app; มี audit trace ของ action |
| SECURITY-15 Exception handling / fail-safe | **Applicable** | global error handler, fail-closed, cleanup |

## 7. Key Requirements Summary
มิว = ผู้ช่วย agentic บน Ollama Cloud ที่ **plan/act/observe/repair** ได้จริงผ่าน harness 3 ชั้น: Interface (typed action/observation), Mechanisms (planning + memory แบบ Mem0+USER.md + tool registry + bounded repair), และ Scaling (วางโครง trace/workflow/state ไว้รองรับหลาย agent) เริ่มที่ CLI chat ภาษาไทย persona เด็กผู้หญิง 18 ขี้เล่น ทำงานใน sandbox พร้อม confirm-before-run.
