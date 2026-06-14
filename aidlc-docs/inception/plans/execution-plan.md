# Execution Plan — Mew Assistant (มิว)

## Detailed Analysis Summary

### Change Impact Assessment
- **User-facing changes**: Yes — CLI chat assistant (new product)
- **Structural changes**: Yes — new agentic harness architecture (3 layers)
- **Data model changes**: Light — memory stores (Mem0 + `USER.md` + session history) under sandbox
- **API changes**: No public API (local CLI). External dependency = Ollama Cloud HTTP API
- **NFR impact**: Yes — security (shell/file exec), reliability (bounded repair), observability (traces)

### Risk Assessment
- **Risk Level**: Medium — local tool execution (shell/file) is the main risk, mitigated by confirm-before-run + sandbox
- **Rollback Complexity**: Easy — greenfield, all code new, no production system
- **Testing Complexity**: Moderate — agent loop + tool registry + memory adapters

## Workflow Visualization

```mermaid
flowchart TD
    Start(["User Request"])

    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/><b>COMPLETED</b>"]
        RA["Requirements Analysis<br/><b>COMPLETED</b>"]
        US["User Stories<br/><b>SKIP</b>"]
        WP["Workflow Planning<br/><b>COMPLETED</b>"]
        AD["Application Design<br/><b>SKIP</b>"]
        UG["Units Generation<br/><b>EXECUTE (inline)</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        CG["Code Generation<br/>4 units<br/><b>EXECUTE</b>"]
        BT["Build and Test + LLM-as-Judge<br/><b>EXECUTE</b>"]
    end

    subgraph OPERATIONS["OPERATIONS PHASE"]
        OPS["Operations<br/>run/observe<br/><b>CONDITIONAL</b>"]
    end

    Start --> WD
    WD --> RA
    RA --> WP
    WP --> UG
    UG --> CG
    CG --> BT
    BT --> OPS
    OPS --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style UG fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style AD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style OPS fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    linkStyle default stroke:#333,stroke-width:2px
```

## Target Project Structure (workspace root)

```text
Mew_Assistant/
├── main.py                     # entry point — starts CLI
├── .env.example                # config template (OLLAMA_API_KEY, MEW_MODEL, ...)
├── .gitignore
├── requirements.txt            # pinned deps
├── README.md
├── mew/
│   ├── __init__.py
│   ├── config.py               # load .env, settings (NFR-1)
│   ├── logging_setup.py        # structured logging, no secrets (SECURITY-03)
│   ├── persona.py              # มิว system prompt (เด็ก 18 ขี้เล่น, ไทย)
│   ├── llm/
│   │   ├── __init__.py
│   │   └── ollama_client.py    # Ollama Cloud: chat + stream + tool calling (FR-1)
│   ├── harness/                # §2 INTERFACE
│   │   ├── __init__.py
│   │   ├── types.py            # Thought, ToolCall, Action, Observation, StepResult
│   │   └── environment.py      # Environment abstraction (register/inspect/execute)
│   ├── tools/                  # tool registry + tools (FR-4 tools, FR-5, FR-6)
│   │   ├── __init__.py
│   │   ├── registry.py         # ToolRegistry + @tool decorator + JSON schema
│   │   ├── permission.py       # confirm-before-run guard + denylist (SECURITY-08/11)
│   │   ├── sandbox.py          # path-jail to ./mew_sandbox (FR-6, SECURITY-05)
│   │   ├── shell_tool.py       # run shell/PowerShell (guarded)
│   │   ├── file_tools.py       # read_file / write_file / list_dir (sandboxed)
│   │   └── util_tools.py       # now (เวลา/วันที่) + calc (เครื่องคิดเลข)
│   ├── mechanisms/             # §3 MECHANISMS
│   │   ├── __init__.py
│   │   ├── agent.py            # plan → act → observe → repair loop (FR-4, FR-7 Q7)
│   │   ├── repair.py           # bounded retry policy (max N, then ask user)
│   │   └── memory/
│   │       ├── __init__.py
│   │       ├── base.py         # MemoryStore interface
│   │       ├── mem0_store.py   # Mem0 adapter (long-term about user)
│   │       ├── user_facts.py   # USER.md reader/updater (AI edits on fact change)
│   │       └── factory.py      # pick Mem0 if available, else simple fallback
│   ├── scaling/                # §4 SCALING SCAFFOLD (abstractions only in v1)
│   │   ├── __init__.py
│   │   ├── trace.py            # TraceStore — serialize/inspect runs (shared artifact)
│   │   └── workflow.py         # Workflow + ExecutionState abstractions (multi-agent ready)
│   └── cli/
│       ├── __init__.py
│       └── chat.py             # REPL, /exit /reset /memory /help, rich streaming
├── tests/
│   ├── test_harness_types.py
│   ├── test_tools.py
│   ├── test_sandbox_permission.py
│   ├── test_memory.py
│   └── test_agent_loop.py
└── mew_sandbox/                # runtime sandbox (gitignored) — USER.md, traces, mem0 data
```

## Phases to Execute

### 🔵 INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED — greenfield)
- [x] Requirements Analysis (COMPLETED)
- [x] User Stories (SKIPPED)
  - **Rationale**: เครื่องมือส่วนตัว ผู้ใช้คนเดียว ไม่มีหลาย persona / ไม่ต้อง acceptance criteria แบบทีม
- [x] Workflow Planning (COMPLETED — this doc)
- [ ] Application Design — **SKIP**
  - **Rationale**: โครงสร้าง component ชัดเจนแล้ว (ตารางด้านบน) ไม่ต้องทำเอกสารออกแบบแยก; รายละเอียดโมดูลอยู่ในแผนนี้
- [x] Units Generation — **EXECUTE (inline)** — แตกเป็น 4 units ด้านล่าง

### Units (Construction order)
1. **U1 — foundation**: `config`, `logging_setup`, `persona`, `llm/ollama_client` (เชื่อม Ollama Cloud, stream, tool-calling)
2. **U2 — harness-core (§2 + tools)**: `harness/types`, `harness/environment`, `tools/*` (registry, permission, sandbox, shell, file, util)
3. **U3 — mechanisms (§3 + §4 scaffold)**: `mechanisms/agent` (plan/act/observe/repair), `mechanisms/repair`, `mechanisms/memory/*` (Mem0 + USER.md), `scaling/*` (trace, workflow/state)
4. **U4 — cli-app**: `cli/chat`, `main.py`, `README`, `.env.example`, `.gitignore`

### 🟢 CONSTRUCTION PHASE (no human gates inside; quality via LLM-as-Judge)
- [ ] Unit Design — **SKIP per-unit design.md** (โครงในแผนนี้พอ; logic ไม่ซับซ้อนถึงขั้นต้องเอกสารแยก)
- [ ] Code Generation — **EXECUTE (ALWAYS)** ทั้ง 4 units + tests, พร้อม NFR self-check
- [ ] Build and Test — **EXECUTE (ALWAYS)** — รัน pytest + import check, LLM-as-Judge loop (≥75, max 5) → Gate 4

### 🟡 OPERATIONS PHASE
- [ ] Operations — **CONDITIONAL** — v1 เป็น local CLI: จะสร้าง ops-summary สั้นๆ (วิธีรัน, จัดการ key, ดู trace) ไม่มี deploy จริง

## Key Design Decisions (โปรดดูตอนรีวิว)

- **DD-1 Memory / Mem0**: ใช้ **Mem0** เป็น long-term memory หลัก แต่ห่อด้วย `MemoryStore` interface + factory:
  ถ้าติดตั้ง `mem0ai` และตั้งค่าได้ → ใช้ Mem0; ถ้าไม่ → fallback เป็น simple JSON fact store เพื่อให้ v1 **รันได้เสมอ ไม่ค้าง**
  (Mem0 ต้องการ LLM+embedder+vector store; จะตั้งให้ใช้ Ollama เป็น provider). `USER.md` เป็นไฟล์ facts ที่มิวอ่านทุก turn และแก้เมื่อ fact เปลี่ยน
- **DD-2 Model**: default `deepseek-v3.1:671b` ผ่าน `.env` (`MEW_MODEL`). ถ้าโมเดลนี้ไม่รองรับ tool-calling ดีพอ ระบบจะยัง chat ได้ปกติ (degrade gracefully)
- **DD-3 Scaling (§4)**: v1 ทำ **abstraction + trace store จริง** (เก็บ run เป็นไฟล์ JSON inspect ได้) แต่ยังเป็น single-agent — interface พร้อมให้หลาย agent มา coordinate ภายหลัง
- **DD-4 Tool calling loop** *(IMPLEMENTED — CR-1, 2026-06-13)*: ใช้ native tool-calling ของ Ollama เป็นหลัก; ถ้าโมเดลไม่รองรับ มี fallback เป็น **text-protocol** (โมเดลตอบ JSON action) — ทำให้ harness ทำงานได้กับหลายโมเดล โค้ดอยู่ที่ [`mew/llm/text_protocol.py`](../../../mew/llm/text_protocol.py) + จุด fallback ใน [`mew/llm/ollama_client.py`](../../../mew/llm/ollama_client.py) (`_chat_text_protocol`, `_force_text_protocol` sticky ทั้ง session). agent loop ไม่ต้องแก้ — client ยังคืน `ChatResult(tool_calls=...)` รูปเดิม
  - **ขอบเขตที่ fallback ช่วยได้ (verify จริงแล้ว)**: โมเดลที่ template render ได้ตอนไม่มี tools เช่น `gemma:2b` (เดิมคืน 400 "does not support tools") → text-protocol ทำให้เรียก tool ได้สำเร็จ ✅
  - **ขอบเขตที่ fallback ช่วยไม่ได้**: โมเดลที่ Jinja template เสียตั้งแต่ load เช่น `scb10x/typhoon2.1-gemma3-4b` (500 `selectattr unknown test 'tool_calls'` ทุก request แม้ไม่ส่ง tools) — prompt layer แก้ไม่ได้ และ Modelfile `TEMPLATE` เป็น Go template จึง override Jinja ที่ฝังใน GGUF ไม่ได้ → ทางออกคือใช้โมเดลที่ template ใช้ได้ หรือรอ template ที่แก้แล้วจาก upstream

## Security Compliance (Security Baseline = ENABLED)
ดูตารางเต็มใน [requirements.md](../requirements/requirements.md) §6. ที่บังคับใช้ในแผนนี้:
SECURITY-03 (logging ไม่มี secret), -05 (validate tool args + sandbox path-jail), -08/-11 (confirm-before-run, แยก permission module, abuse cases), -09 (error generic ต่อผู้ใช้), -10 (pin deps), -12 (API key ใน .env), -15 (fail-closed + global error handler).

## Success Criteria
- **Primary Goal**: มิวคุยผ่าน CLI ได้, เชื่อม Ollama Cloud จริง, เรียก tool (shell/file/util) แบบ plan→act→observe→repair, มีความจำ (Mem0+USER.md), ทำงานใน sandbox อย่างปลอดภัย
- **Key Deliverables**: โครงสร้างโปรเจคทั้งหมด + โค้ดรันได้ + tests + README
- **Quality Gates**: pytest ผ่าน, import สะอาด, LLM-as-Judge ≥ 75

## Estimated Timeline
- **Total Stages to Execute**: Units Generation (inline) → Code Generation (4 units) → Build & Test → (Operations summary)
- **Estimated Duration**: 1 construction pass + up to 5 judge iterations
