# Requirements Clarification Questions — Mew Assistant (มิว)

กรุณาตอบโดยใส่ตัวอักษรหลัง `[Answer]:` ของแต่ละข้อ ถ้าไม่มีตัวเลือกไหนตรง ให้เลือกข้อ "Other" แล้วอธิบายต่อท้ายได้เลย ตอบเสร็จพิมพ์ว่า "done" / "เสร็จแล้ว"

> บริบท: โปรเจค "มิว" = ผู้ช่วยส่วนตัวแบบ Jarvis ใช้ Ollama Cloud เป็นหลัก เริ่มจาก CLI chat และต้องการสถาปัตยกรรม **harness 3 ชั้น** (Interface §2 / Mechanisms §3 / Scaling §4)

---

## Question 1
v1 (รอบแรก) อยากให้ครอบคลุม harness แค่ไหน? (สเกลได้ทีหลังเสมอ)

A) Interface + Mechanisms เต็มรูปแบบ ส่วน Scaling (§4) วาง "โครงรองรับ" ไว้ก่อน (interface/abstraction) แต่ยังไม่ทำหลาย agent จริง — แนะนำ

B) ทำครบ 3 ชั้นเลยตั้งแต่ v1 รวม multi-agent coordination จริง (ใหญ่/ซับซ้อนกว่า)

C) เอาแค่ Interface (§2) + chat loop ให้คุยกับ Ollama ได้ก่อน ค่อยเพิ่ม Mechanisms/Scaling รอบถัดไป

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 2
"เครื่องมือ (tools)" ที่มิวควรเรียกใช้ได้ใน v1 (ตอบได้หลายตัว เช่น A,C,D) — นี่คือหัวใจของการ "ลงมือทำ" ไม่ใช่แค่ตอบ

A) สั่งรันคำสั่งใน shell / PowerShell (มีระบบขออนุญาตก่อนรัน)

B) อ่าน/เขียนไฟล์ในเครื่อง (file system)

C) ค้นเว็บ / ดึงหน้าเว็บ (web search / fetch)

D) เวลา/วันที่ และเครื่องคิดเลข (utility พื้นฐาน)

E) Google Calendar / Drive (มี MCP เชื่อมอยู่แล้วในเครื่องนี้)

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 3
ระบบความจำ (memory) ของมิวเก็บที่ไหนใน v1?

A) ไฟล์ JSON ในเครื่อง (ง่ายสุด เห็นไฟล์ตรงๆ) — แนะนำสำหรับเริ่มต้น

B) SQLite (มี query ได้ จัดการ session/ประวัติได้ดีกว่า)

C) Vector DB สำหรับ semantic memory (เช่น Chroma) — ค้นความจำด้วยความหมาย

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 4
โมเดลหลักบน Ollama Cloud ที่จะให้มิวใช้ (เลือกที่อยากตั้งเป็น default ได้ เปลี่ยนใน .env ภายหลังได้)

A) gpt-oss:120b (ความสามารถสูง รองรับ tool calling ดี) — แนะนำ

B) gpt-oss:20b (เบา/เร็ว/ถูกกว่า)

C) qwen3-coder:480b (เน้นงานโค้ด)

D) deepseek-v3.1:671b (ทั่วไป ฉลาด)

X) Other (ระบุชื่อโมเดลหลัง [Answer]:)

[Answer]: 

## Question 5
ภาษาที่มิวใช้ตอบโต้หลักๆ

A) ไทยเป็นหลัก แต่เข้าใจ/ตอบอังกฤษได้

B) อังกฤษเป็นหลัก

C) สองภาษา ผสมตามที่ผู้ใช้พิมพ์มา

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 6
บุคลิกของมิว (persona / system prompt) อยากให้เป็นแนวไหน?

A) สุภาพ มืออาชีพ กระชับ แบบ Jarvis — แนะนำ

B) เป็นกันเอง สนุก มีอารมณ์ขัน

C) ตรงไปตรงมา เน้นทำงาน ไม่อ้อมค้อม

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 7
"การทำงานข้ามเวลา + repair" (§3): เมื่อมิว plan หลายขั้นแล้วขั้นใดขั้นหนึ่งล้มเหลว ควรให้ทำอะไร?

A) ลองซ่อม/retry อัตโนมัติได้สูงสุด N ครั้ง แล้วถ้ายังไม่ได้ค่อยถามผู้ใช้ — แนะนำ

B) หยุดทันทีแล้วถามผู้ใช้ทุกครั้งที่ล้มเหลว (ปลอดภัยสุด)

C) retry ไม่จำกัดจนกว่าจะสำเร็จหรือผู้ใช้สั่งหยุด

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 8: Security Extensions
ให้บังคับใช้กฎ Security baseline เป็น constraint แบบ blocking ไหม?

A) Yes — บังคับใช้ทุกกฎ SECURITY (แนะนำเมื่อจะมีการรัน shell / เข้าถึงไฟล์ / เก็บ API key)

B) No — ข้ามกฎ SECURITY (เหมาะกับ PoC / prototype ทดลอง)

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 

## Question 9: Property-Based Testing Extension
ให้บังคับใช้ Property-Based Testing (PBT) ไหม?

A) Yes — บังคับทุกกฎ PBT (เหมาะกับงานที่มี business logic / parsing / serialization)

B) Partial — ใช้ PBT เฉพาะ pure functions และ serialization round-trips

C) No — ข้าม PBT (เหมาะกับ v1 ที่เป็น integration layer บางๆ) — เหมาะกับเริ่มต้น

X) Other (อธิบายหลัง [Answer]:)

[Answer]: 
