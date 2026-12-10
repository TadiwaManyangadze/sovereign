### sovereign: Synthetic (generated)

| Entity | Gold | Precision | Recall | F1 | Leak rate |
|---|---|---|---|---|---|
| ADDRESS | 107 | 1.000 | 1.000 | 1.000 | 0.000 |
| EMAIL | 117 | 1.000 | 1.000 | 1.000 | 0.000 |
| PERSON | 308 | 0.983 | 0.773 | 0.865 | 0.227 |
| ZW_NATIONAL_ID | 145 | 0.736 | 1.000 | 0.848 | 0.000 |
| ZW_PHONE | 196 | 1.000 | 0.939 | 0.968 | 0.061 |

Prompts: 500 | Gold entities: 873 | **Overall leak rate: 9.4%**
PERSON recall, names in gazetteer: 194/196 (99%) | not in gazetteer: 44/112 (39%)
False positives by prompt group: {'lookalike': 52, 'pii': 4}
Example false positives: ZW_NATIONAL_ID: '26-8073915 J 31' (lookalike); ZW_NATIONAL_ID: '84-766754 K 20' (lookalike); ZW_NATIONAL_ID: '27-4537001 B 23' (lookalike); ZW_NATIONAL_ID: '68-7053166 K 34' (lookalike); ZW_NATIONAL_ID: '78-9262579 K 38' (lookalike); ZW_NATIONAL_ID: '42-1474158 H 12' (lookalike); PERSON: 'Chigumba' (pii); ZW_NATIONAL_ID: '45-235861 K 97' (lookalike); ZW_NATIONAL_ID: '79-6117548 A 60' (lookalike); ZW_NATIONAL_ID: '89-7819145 F 21' (lookalike)

### sovereign: Handwritten (different style)

| Entity | Gold | Precision | Recall | F1 | Leak rate |
|---|---|---|---|---|---|
| ADDRESS | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| EMAIL | 3 | 1.000 | 1.000 | 1.000 | 0.000 |
| PERSON | 12 | 1.000 | 0.833 | 0.909 | 0.167 |
| ZW_NATIONAL_ID | 2 | 1.000 | 1.000 | 1.000 | 0.000 |
| ZW_PHONE | 4 | 1.000 | 1.000 | 1.000 | 0.000 |

Prompts: 20 | Gold entities: 25 | **Overall leak rate: 8.0%**
PERSON recall, names in gazetteer: 5/5 (100%) | not in gazetteer: 5/7 (71%)
