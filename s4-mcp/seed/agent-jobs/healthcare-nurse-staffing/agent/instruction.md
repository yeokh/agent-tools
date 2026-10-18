# Nurse Staffing Plan

Role: Nursing house supervisor. Build the night-shift (19:00–07:00) RN assignment plan for each unit.

## Task
1. Load `census.csv` (patients per unit with acuity 1–4) and `roster.csv` (available nurses) from the inbox.
2. Required RNs per unit = ceil(patients ÷ ratio), using these ratios: ICU 1:2, Step-Down 1:3, Telemetry 1:4, Med-Surg 1:5, ED 1:4. Add 1 RN to a unit if ≥30% of its patients are acuity 4.
3. Assign nurses so that:
   - Each nurse works only on units listed in their `competencies`
   - No nurse goes over 60 hours in the rolling 7 days (`hours_last_7d` + 12) or works a shift within 10 hours of their last one ended
   - Float pool and agency nurses are used before mandatory overtime
   - Every unit has at least one RN with `charge_qualified = Yes`
4. Report each unit's shortfall or surplus, and how it was resolved (float, call-in, agency, or unresolved).

## Output (outbox)
- `staffing_plan.csv` — `unit,nurse_id,name,role,source,notes`
- `staffing_summary.md` — required vs. assigned RNs per unit, gaps, rule violations avoided, and actions for the supervisor

## Completion
- Process each input file exactly once; do not re-read inputs after writing their output.
- If a file or record can't be parsed, log it as an issue and continue. Do not retry or try to repair it.
- Do not ask questions or wait for input; make a reasonable assumption and note it.
- After all output files exist, verify each once, then stop and reply `DONE: <n> files processed, <m> issues`.
