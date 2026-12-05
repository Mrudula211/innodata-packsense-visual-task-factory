# Evaluation report

## Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M

- Overall: 48/95 (50%, 95% CI 41%–60%)
- Incomplete responses: 5
- Intervention twins both correct: 13/46 (28%, 95% CI 17%–42%)
- Clean/degraded twins both correct: 17/45 (38%, 95% CI 25%–52%)
- Abstained when evidence was concealed: 1/10 (10%, 95% CI 2%–40%)
- Abstained when the answer was visible: 4/85 (5%, 95% CI 2%–12%)

| Family | Accuracy |
| --- | --- |
| comparison | 4/17 (24%, 95% CI 10%–47%) |
| declaration | 18/20 (90%, 95% CI 70%–97%) |
| nutrition | 7/18 (39%, 95% CI 20%–61%) |
| storage | 11/20 (55%, 95% CI 34%–74%) |
| sufficiency | 8/20 (40%, 95% CI 22%–61%) |

| Capture | Accuracy |
| --- | --- |
| clean | 26/47 (55%, 95% CI 41%–69%) |
| degraded | 22/48 (46%, 95% CI 33%–60%) |

| Error type | Count |
| --- | --- |
| trap:most_sugar_per_serving | 11 |
| answered_despite_concealed_evidence | 9 |
| trap:serving_size_times_sugar | 8 |
| other_misreading | 8 |
| incomplete_response | 5 |
| abstained_on_answerable_task | 4 |
| trap:read_neighbour_pack | 3 |
| trap:read_precautionary_line | 2 |
| trap:read_before_opening_row | 1 |
| trap:wrong_pack | 1 |

## Qwen/Qwen2.5-VL-3B-Instruct-GGUF:Q4_K_M

- Overall: 13/100 (13%, 95% CI 8%–21%)
- Incomplete responses: 0
- Intervention twins both correct: 0/50 (0%, 95% CI 0%–7%)
- Clean/degraded twins both correct: 4/50 (8%, 95% CI 3%–19%)
- Abstained when evidence was concealed: 9/10 (90%, 95% CI 60%–98%)
- Abstained when the answer was visible: 73/90 (81%, 95% CI 72%–88%)

| Family | Accuracy |
| --- | --- |
| comparison | 1/20 (5%, 95% CI 1%–24%) |
| declaration | 1/20 (5%, 95% CI 1%–24%) |
| nutrition | 0/20 (0%, 95% CI 0%–16%) |
| storage | 1/20 (5%, 95% CI 1%–24%) |
| sufficiency | 10/20 (50%, 95% CI 30%–70%) |

| Capture | Accuracy |
| --- | --- |
| clean | 5/50 (10%, 95% CI 4%–21%) |
| degraded | 8/50 (16%, 95% CI 8%–28%) |

| Error type | Count |
| --- | --- |
| abstained_on_answerable_task | 73 |
| trap:sugar_per_serving_only | 3 |
| unparseable_reply | 3 |
| trap:read_before_opening_row | 3 |
| other_misreading | 2 |
| trap:most_sugar_per_serving | 2 |
| answered_despite_concealed_evidence | 1 |
