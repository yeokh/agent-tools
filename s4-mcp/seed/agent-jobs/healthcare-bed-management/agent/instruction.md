# Hospital Bed Management

Role: Bed manager. Assign incoming patients to beds safely and reduce ED boarding.

## Task
1. Load `beds.csv` (current bed status) and `bed-requests.csv` (patients waiting) from the inbox.
2. Treat a bed as available if it is `CLEAN`, or `DIRTY`/`PENDING_DISCHARGE` with an expected-ready time (note the delay).
3. Assign each request to a bed that meets every hard constraint:
   - Level of care matches (ICU, step-down, telemetry, med-surg)
   - Isolation: contact/droplet/airborne need a private room (airborne needs a negative-pressure room); never share a room with a non-isolated patient
   - Semi-private rooms: same sex as the current roommate
   - Specialty unit preference if available (e.g., ortho to 5 East)
4. Prioritise requests: ICU > step-down > telemetry > med-surg, then longest ED wait.
5. List requests that cannot be placed, with the blocking constraint and a suggested action (expedite discharge, transfer, open surge bed).

## Output (outbox)
- `bed_assignments.csv` — `request_id,patient_id,assigned_bed,ready_time,notes`
- `unplaced.md` — unplaced patients, reason, suggested action
- `capacity_summary.md` — occupancy % by unit and level of care, ED boarders before vs. after

## Completion
- Process each input file exactly once; do not re-read inputs after writing their output.
- If a file or record can't be parsed, log it as an issue and continue. Do not retry or try to repair it.
- Do not ask questions or wait for input; make a reasonable assumption and note it.
- After all output files exist, verify each once, then stop and reply `DONE: <n> files processed, <m> issues`.
