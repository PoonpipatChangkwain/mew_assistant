# Harness — ชั้น Interface ของมิว (§2)

> เอกสารนี้อธิบาย **harness** ของมิวแบบละเอียดทุกด้าน: มันคืออะไร แก้ปัญหาอะไร
> ประกอบด้วยอะไร ไหลยังไง ความปลอดภัยอยู่ตรงไหน และต่อกับชั้นอื่นยังไง
> โค้ดจริงอยู่ที่ [`mew/harness/`](mew/harness/)

---

## 1. harness คืออะไร และมีไว้ทำไม

โมเดลภาษา **พ่นข้อความอิสระ + คำขอเรียกเครื่องมือ (tool calls) ออกมาเป็น "string"**
ปัญหาคือ ถ้าระบบที่เหลือต้องไปนั่ง parse string เอง มันจะเปราะ ตรวจสอบยาก
แชร์/เล่นซ้ำไม่ได้ และความปลอดภัยจะกระจัดกระจาย

**harness คือชั้นที่เปลี่ยน output ของโมเดลให้กลายเป็น object ที่มี type ชัดเจน
ตรวจสอบได้ และ serialize ลง JSON ได้** เพื่อให้ส่วนที่เหลือของระบบ "คิดบนข้อมูล
ไม่ใช่บน string"

หลักการ 2 ข้อของชั้นนี้:

1. **Typed structures** — ทุกอย่างที่โมเดลทำกลายเป็น dataclass: `Thought`, `ToolCall`,
   `Action`, `Observation`, `StepResult`
2. **Single chokepoint** — เครื่องมือทุกตัวถูกเรียกผ่าน `Environment.execute()` ทางเดียว
   เท่านั้น ไม่มีใครเรียก handler ตรงๆ ได้ → ทำให้ boundary ปลอดภัยและ inspectable

harness เป็น **ชั้นล่างสุด** ในสถาปัตยกรรม 3 ชั้น (§2 Interface → §3 Mechanisms →
§4 Scaling) ชั้นบนทั้งหมดพึ่งพามัน แต่มันไม่พึ่งพาใคร

---

## 2. โครงสร้างไฟล์

```
mew/harness/
├── __init__.py        # re-export ของทุก type + Environment
├── types.py           # frozen dataclasses — โครงสร้างข้อมูลของ harness
└── environment.py     # Environment — จุดเดียวที่รันเครื่องมือทั้งหมด
```

| ไฟล์ | หน้าที่ |
|---|---|
| [`types.py`](mew/harness/types.py) | นิยาม **ข้อมูล** (data) ของ harness |
| [`environment.py`](mew/harness/environment.py) | นิยาม **พฤติกรรม** (behavior) — การรันเครื่องมือ |
| [`__init__.py`](mew/harness/__init__.py) | รวม export: `Thought, ToolCall, Action, Observation, StepResult, StepStatus, Environment, ToolNotFound` |

---

## 3. ด้านข้อมูล — `types.py`

ทุก class เป็น `@dataclass(frozen=True)` (immutable — สร้างแล้วแก้ไม่ได้ ป้องกัน
state ปนเปื้อนระหว่าง step) และทุกตัวมี `.to_dict()` สำหรับลง JSON trace

### 3.1 `Thought` — เหตุผลของโมเดล
```python
Thought(text: str, created_at: float)
```
ข้อความ reasoning ของโมเดลในแต่ละ step (ส่วน "คิด" ของลูป) `created_at` ประทับเวลาตอนสร้าง

### 3.2 `ToolCall` — เจตนาจะเรียกเครื่องมือ
```python
ToolCall(name: str, arguments: dict, call_id: str | None)
```
คำขอเรียกเครื่องมือชื่อ `name` พร้อม `arguments` — `call_id` ไว้ผูกกับผลลัพธ์ (ถ้า provider ให้มา)

### 3.3 `Action` — แผนหนึ่งก้าว
```python
Action(thought: Thought | None, tool_call: ToolCall)
```
จับคู่ "ความคิด" เข้ากับ "เครื่องมือที่จะเรียก" = หนึ่ง planned step `thought` เป็น
`None` ได้ถ้าโมเดลไม่ได้ให้เหตุผลมา

### 3.4 `Observation` — ผลที่ environment รายงานกลับ
```python
Observation(tool: str, output: str, ok: bool = True,
            error: str | None = None, data: dict = {}, created_at: float)
```
นี่คือ type ที่สำคัญที่สุดด้านความปลอดภัย:
- `output` — ข้อความที่ **ปลอดภัยจะโชว์ผู้ใช้** (ภาษาไทย)
- `ok` — สำเร็จไหม
- `error` — **โค้ด error** สำหรับ logic ภายใน (`tool_not_found`, `denylisted`,
  `denied_by_user`, `tool_error`, `internal:<ExcName>`) — ไม่ใช่ข้อความให้ผู้ใช้อ่าน
- `data` — payload เสริมแบบ structured (เผื่อชั้นบนใช้)

> หลักความปลอดภัย: error รายละเอียดอยู่ใน log/`error` code, ส่วน `output` ที่ผู้ใช้เห็น
> เป็นข้อความ generic เสมอ (SECURITY-09)

### 3.5 `StepStatus` — สถานะของก้าว (enum)
```python
OK = "ok"          # สำเร็จ
FAILED = "failed"  # ล้มเหลว (จะเข้าสู่ repair)
DENIED = "denied"  # ผู้ใช้ปฏิเสธ confirmation
```

### 3.6 `StepResult` — หนึ่งก้าวเต็มวงจร
```python
StepResult(action: Action, observation: Observation, status: StepStatus)
```
รวม plan→act→observe ครบหนึ่งก้าว เป็นหน่วยที่ trace (§4) เก็บลง JSON
นี่คือตัวที่ทำให้ "หนึ่งเทิร์น" กลายเป็น artifact ที่อ่านย้อนหลังได้

**ความสัมพันธ์:**
```
StepResult
├── action: Action
│   ├── thought: Thought
│   └── tool_call: ToolCall
├── observation: Observation
└── status: StepStatus
```

---

## 4. ด้านพฤติกรรม — `environment.py`

`Environment` คือ **surface เดียว** ระหว่าง agent กับโลกภายนอก สร้างจาก
`ToolRegistry` (เครื่องมือทั้งหมด) + `PermissionGuard` (ความปลอดภัย)

```python
Environment(registry: ToolRegistry, guard: PermissionGuard)
```

### 4.1 เมธอด

| เมธอด | ทำอะไร |
|---|---|
| `tool_specs()` | คืน JSON-schema payload ของเครื่องมือ ให้โมเดลเรียกแบบ native tool-calling |
| `describe_tools()` | คืน list เครื่องมือแบบอ่านได้ (สำหรับ fallback protocol แบบ text) |
| `execute(call)` | **หัวใจ** — รัน tool call หนึ่งครั้ง คืน `Observation` เสมอ |

### 4.2 `execute()` — 3 ด่านความปลอดภัย

`execute()` ออกแบบให้ **ไม่ raise สำหรับ error ของเครื่องมือเลย** — มันแปลงทุกความ
ล้มเหลวเป็น `Observation(ok=False)` เพื่อไม่ให้ลูปของ agent ล่ม

```
ToolCall เข้ามา
   │
   ▼
[0] หาเครื่องมือใน registry ─── ไม่เจอ → Observation(ok=False, error="tool_not_found")
   │ เจอ
   ▼
[1] DENYLIST (เฉพาะ shell) ─── โดน → Observation(ok=False, error="denylisted")
   │ ผ่าน                              "คำสั่งนี้อันตรายเกินไป มิวไม่รันให้นะ 🙅‍♀️"
   ▼
[2] CONFIRM (ถ้า dangerous) ── ปฏิเสธ → Observation(ok=False, error="denied_by_user")
   │ อนุญาต
   ▼
[3] รัน handler
   ├── สำเร็จ      → Observation(ok=True, output=...)
   ├── ToolError   → Observation(ok=False, error="tool_error")
   └── Exception   → Observation(ok=False, error="internal:<ExcName>")
                      "เกิดข้อผิดพลาดภายในขณะรันเครื่องมือ" (generic — SECURITY-09)
```

**ด่าน 1 — Denylist:** ทำเฉพาะเครื่องมือ `shell` เรียก `guard.check_command()`
เช็ค command กับ blacklist (regex) ของคำสั่งทำลายล้าง ก่อนถึง confirmation ด้วยซ้ำ →
deny by default บนเคสที่รู้ว่าอันตราย

**ด่าน 2 — Confirm-before-run:** เครื่องมือที่ `dangerous=True` (เปลี่ยน state เช่น
`shell`, `write_file`) ต้องผ่าน `guard.confirm()` ถ้าไม่มีฟังก์ชัน confirm → **fail
closed (deny)** ไม่แอบรัน

**ด่าน 3 — Execute:** จับ `ToolError` (เครื่องมือรายงานเองว่าพัง) แยกจาก `Exception`
ทั่วไป (bug ที่ไม่คาดคิด) — ตัวหลัง log แบบเต็ม (`logger.exception`) แต่บอกผู้ใช้แบบ generic

### 4.3 ทำไม "ทางเดียว" ถึงสำคัญ

เพราะ **ไม่มีโค้ดส่วนไหนเรียก `tool.handler()` ตรงๆ** ทุกการรันต้องผ่าน `execute()`
จึงการันตีได้ว่า:
- ทุกคำสั่ง shell ผ่าน denylist
- ทุกเครื่องมืออันตรายผ่าน confirmation
- ทุก error ถูกแปลงเป็น Observation ที่ปลอดภัย
- ทุกก้าวบันทึก trace ได้

ถ้ามีทางอื่นเรียก handler ได้ การันตีพวกนี้พังหมด — นี่คือเหตุผลที่ chokepoint เป็น
invariant ที่ต้องรักษา

---

## 5. โครงสร้างที่ harness พึ่งพา (จาก `mew/tools/`)

harness ไม่ได้นิยามเครื่องมือเอง มันรับมาจาก:

### 5.1 `ToolRegistry` ([`registry.py`](mew/tools/registry.py))
ถือ `Tool` ทุกตัวและ dispatch ตามชื่อ แต่ละ `Tool` มี:
```python
Tool(name, description, parameters,   # parameters = JSON schema ของ args
     handler, dangerous=False, preview_fn=None)
```
- `spec()` → คืน function-spec สไตล์ Ollama/OpenAI ให้โมเดล
- `preview(args)` → ข้อความสรุปสำหรับ confirmation (ถ้าไม่มี `preview_fn` ใช้ `name(args)`)
- `register()` กันลงทะเบียนชื่อซ้ำ (raise)

### 5.2 `PermissionGuard` ([`permission.py`](mew/tools/permission.py))
logic ความปลอดภัยทั้งหมดรวมศูนย์ที่นี่ (FR-5, SECURITY-08/-11):

- **`check_command(command)`** — เทียบกับ `_HARD_DENY` (regex list) ครอบคลุมทั้ง
  POSIX และ Windows PowerShell/cmd: fork bomb, `mkfs`, `dd of=/dev/`, `shutdown`/
  `reboot`, `Stop-Computer`, `Format-Volume`, `format C:`, `-Recurse + -Force` (คู่กัน),
  `rmdir /s`, `del /s` + ฟังก์ชัน `_rm_is_recursive_force()` จับ `rm -rf`/`-fr`/`-Rf`/
  `--recursive --force` ทุกลำดับ
- **`confirm(preview, dangerous)`** — เครื่องมือ read-only auto-allow; เครื่องมืออันตราย
  ต้อง confirm; ไม่มี `confirm_fn` → fail closed

> ทำไมต้องครอบ Windows: shell tool รัน **PowerShell บน Windows** (เป้าหมายหลัก)
> เพิ่ม pattern ใหม่ต้องเพิ่มที่นี่ ไม่ใช่ที่อื่น

---

## 6. harness ถูกใช้งานยังไง — มุมจาก agent loop

[`Agent.run_turn`](mew/mechanisms/agent.py) (§3) คือผู้บริโภคหลักของ harness:

```python
# แต่ละ tool call ที่โมเดลขอ → แปลงเป็น typed StepResult
call = ToolCall(name=tc.name, arguments=tc.arguments, call_id=tc.call_id)
action = Action(thought=Thought(text=thought), tool_call=call)
observation = self.env.execute(call)        # ← chokepoint เดียว
step = StepResult(action=action, observation=observation, status=status)
```

ลำดับในหนึ่งเทิร์น:
1. สร้าง system message (persona + memory) แล้วเรียกโมเดลพร้อม `env.tool_specs()`
2. ถ้าโมเดลขอเครื่องมือ → loop เรียก `env.execute()` ทีละตัว → ป้อน `observation.output`
   กลับเข้า messages เป็น `role: "tool"`
3. ทำซ้ำจน "ตอบโดยไม่ขอเครื่องมือ" หรือชน `max_steps` (แล้ว `_force_final` ขอสรุปแบบไม่มี tool)
4. ถ้าเครื่องมือ fail → `RepairPolicy` (§3) retry ได้สูงสุด N ครั้ง แล้วบอกโมเดลให้หยุด
   ถามผู้ใช้ — สังเกตว่า `_execute_step` เป็นคนแปะข้อความเตือนลงใน `Observation`
5. ทุก `StepResult.to_dict()` ถูก append ลง trace

### การเชื่อมกับ §4 Scaling — `TraceStore`
[`trace.py`](mew/scaling/trace.py) เอา `to_dict()` ของ harness types ไปเขียนเป็นไฟล์
JSON ใต้ `<sandbox>/traces/trace-NNNN.json` ทำให้หนึ่งเทิร์น = artifact ที่อ่านย้อน/
แชร์/เล่นซ้ำได้ (เตรียมไว้สำหรับงาน multi-agent อนาคต) การเขียน trace เป็น best-effort
ไม่ทำให้ผู้ช่วยล่ม

---

## 7. จุดประกอบทุกอย่างเข้าด้วยกัน

[`mew/cli/chat.py`](mew/cli/chat.py) `build_agent()` คือ composition root:
```
Sandbox → ToolRegistry → PermissionGuard → Environment → Memory → Agent
```
ถ้าจะเพิ่มเครื่องมือหรือแก้การประกอบ ทำที่นี่

---

## 8. สรุป invariants ที่ต้องรักษา

| Invariant | ทำไม |
|---|---|
| เครื่องมือเรียกผ่าน `Environment.execute()` ทางเดียว | การันตี denylist + confirm + error-handling + trace |
| `execute()` ไม่ raise สำหรับ error ของเครื่องมือ | ลูป agent ต้องไม่ล่ม ทุก fail = `Observation(ok=False)` |
| types เป็น `frozen=True` | กัน state ปนเปื้อนข้าม step |
| `Observation.output` ปลอดภัยต่อผู้ใช้, รายละเอียดอยู่ใน `error`/log | SECURITY-09 |
| ไม่มี `confirm_fn` หรือ command เข้า denylist → **deny** | fail closed |
| เพิ่ม pattern อันตราย → ที่ `permission.py` เท่านั้น | รวมศูนย์ security logic |
| เครื่องมือที่ mutate state → `dangerous=True` + `preview_fn` | เข้าสู่ confirmation ถูกต้อง |
```
