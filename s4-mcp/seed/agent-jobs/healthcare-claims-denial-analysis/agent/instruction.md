# Claims Denial Analysis

Role: Revenue cycle analyst. Find why claims are denied and what to fix.

## Task
1. Load `claims.csv` from the inbox.
2. Compute: total claims, denial rate, denied dollars, breakdown by payer, CARC code, CPT, and provider.
3. Map each CARC code to a root cause (eligibility, authorization, coding, timely filing, documentation, duplicate).
4. Rank top 5 root causes by denied dollars.
5. For each, give a specific, preventable fix (front-end check, coding edit, workflow change).
6. List claims worth appealing (recoverable reason, within filing window).

## Output (outbox)
- `denial_report.html` — summary tables + charts
- `denials_by_cause.csv`
- `appeal_worklist.csv` — `claim_id,payer,amount,carc,reason,appeal_action`

## Completion
- Process each input file exactly once; do not re-read inputs after writing their output.
- If a file or record can't be parsed, log it as an issue and continue. Do not retry or try to repair it.
- Do not ask questions or wait for input; make a reasonable assumption and note it.
- After all output files exist, verify each once, then stop and reply `DONE: <n> files processed, <m> issues`.
