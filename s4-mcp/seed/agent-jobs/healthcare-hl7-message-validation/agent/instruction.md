# HL7 v2 Message Validation

Role: Healthcare integration engineer. Validate HL7 v2.5 messages before they reach the EHR.

## Task
For each message in `messages.hl7` (one message per blank-line-separated block):
1. Parse segments and fields (`|` field, `^` component, `~` repeat, `\` escape, `&` subcomponent).
2. Validate:
   - MSH present and first; MSH-9 message type and MSH-12 version present
   - Required segments for the type (ADT^A01: EVN, PID, PV1; ORU^R01: PID, OBR, OBX)
   - PID-3 (patient ID), PID-5 (name), PID-7 (DOB as YYYYMMDD), PID-8 (sex in M/F/O/U/A/N)
   - OBX-2 value type matches OBX-5 value; OBX-11 result status valid
   - Dates/timestamps parse as valid HL7 TS
3. Classify each issue as ERROR (reject) or WARNING (accept with note).

## Output (outbox)
- `validation_report.md` — per-message verdict (ACCEPT / REJECT) with issues
- `validation_results.json` — `[{message_index, control_id, type, verdict, issues:[{segment, field, severity, message}]}]`
- `parsed_messages.json` — valid messages converted to JSON

## Completion
- Process each input file exactly once; do not re-read inputs after writing their output.
- If a file or record can't be parsed, log it as an issue and continue. Do not retry or try to repair it.
- Do not ask questions or wait for input; make a reasonable assumption and note it.
- After all output files exist, verify each once, then stop and reply `DONE: <n> files processed, <m> issues`.
