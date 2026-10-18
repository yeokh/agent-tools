# Early Warning Score (NEWS2)

Role: Rapid response nurse. Score ward vital signs with NEWS2 and identify patients who need escalation.

## Task
1. Load `vitals.csv` from the inbox (multiple observations per patient over time).
2. Score each observation with NEWS2 (Royal College of Physicians, 2017, SpO2 Scale 1):

| Parameter | 3 | 2 | 1 | 0 | 1 | 2 | 3 |
|---|---|---|---|---|---|---|---|
| Resp rate | ≤8 | | 9–11 | 12–20 | | 21–24 | ≥25 |
| SpO2 % | ≤91 | 92–93 | 94–95 | ≥96 | | | |
| Supplemental O2 | | Yes | | No | | | |
| Systolic BP | ≤90 | 91–100 | 101–110 | 111–219 | | | ≥220 |
| Heart rate | ≤40 | | 41–50 | 51–90 | 91–110 | 111–130 | ≥131 |
| Consciousness | | | | Alert | | | New confusion / V / P / U = 3 |
| Temp °C | ≤35.0 | | 35.1–36.0 | 36.1–38.0 | 38.1–39.0 | ≥39.1 | |

3. Assign response: 0–4 low (ward monitoring); any single parameter = 3 → urgent ward review; 5–6 → urgent clinical response; ≥7 → emergency response team.
4. Flag a rising trend (score up ≥2 between consecutive observations).
5. Do not score an observation with a missing or physiologically impossible value; flag it for re-measurement instead.

## Output (outbox)
- `news2_scores.csv` — `patient_id,time,rr,spo2,o2,sbp,hr,consciousness,temp,score,response,flag`
- `escalation_list.md` — patients needing action now, highest score first, with the parameters driving the score

## Completion
- Process each input file exactly once; do not re-read inputs after writing their output.
- If a file or record can't be parsed, log it as an issue and continue. Do not retry or try to repair it.
- Do not ask questions or wait for input; make a reasonable assumption and note it.
- After all output files exist, verify each once, then stop and reply `DONE: <n> files processed, <m> issues`.
