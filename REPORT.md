# דוח: Token Economics לסוכן המחקר

**שם:** יעל קרויזר

> כל המספרים: 30 משימות (20 ב־`tasks.jsonl` + 10 ב־`my_tasks.jsonl`) × 3 ניסיונות, `LLM_BACKEND=sim`. התוצאות דטרמיניסטיות: אותה הרצה נותנת אותם מספרים.

## חלק 1: לפני השינוי

| | baseline |
|---|---|
| עלות לתשובה ($) | 0.0158 |
| p50 / p95 (שניות) | 9.0 / 13.9 |
| task_pass_rate | 0.93 (28 מתוך 30) |

**כמה קריאות למודל יש בריצה טיפוסית, ולמה ה־input של הקריאה האחרונה גדול מזה של הראשונה?**

בריצה טיפוסית יש **3 קריאות** למודל: (1) הסוכן מחליט מה לחפש וקורא ל־`search`; (2) הוא מקבל את תוצאות החיפוש ופותח מסמכים עם `fetch`; (3) הוא מקבל את המסמכים וכותב תשובה. דוגמה (c01, אחריות סוללה 2023 מול 2025):

| קריאה | input tokens | output tokens |
|---|---|---|
| 1 | 982 | 136 |
| 2 | 1,464 | 163 |
| 3 | 2,141 | 264 |

ה־API הוא stateless: בכל קריאה שולחים מחדש **את כל מה שהיה עד עכשיו**: ה־tools, ה־system prompt (כולל קטלוג המסמכים), השאלה, ה־tool calls הקודמים ותוצאות הכלים (תוצאות החיפוש, וטקסט מלא של כל מסמך שנפתח). לכן ה־input גדל בכל סבב, ובלי cache משלמים שוב ושוב על אותו prefix. כ־80% מה־input של הקריאה השלישית כבר נשלח בקריאות הקודמות.

**אם הסוכן עונה על 2,000 שאלות ביום, כמה זה עולה בחודש?**

0.0158 $ × 2,000 × 30 = **כ־948 $ לחודש** (כ־11,400 $ בשנה).

## חלק 2: Prompt caching

| | baseline | cached-before-fix | cached |
|---|---|---|---|
| עלות לתשובה ($) | 0.0158 | 0.0123 (‎-22%) | 0.0101 (‎-36%) |
| cache (חלק ה־input מה־cache) | 0% | 47% | 65% |
| prefix | 0% | 0% | 99% |
| p50 / p95 | 9.0 / 13.9 | 8.8 / 13.5 | 8.6 / 13.4 |

**מה שבר את ה־cache, איך מצאת את זה, ואיך תיקנת בלי לאבד את המידע?**

*2a:* ב־`build_request` (`research/llm.py`) הוספתי שני breakpoints: `system` הפך לרשימה עם בלוק טקסט אחד שנושא `cache_control: {"type": "ephemeral"}`, ונוסף `cache_control` ברמת הבקשה (automatic caching), שמסמן את הבלוק האחרון בכל סבב.

*הסימפטום:* אחרי 2a העמודה `cache` עלתה ל־47%, אבל `prefix` נשאר 0%. כלומר בתוך ריצה אחת (סבב 2 ו־3 קוראים את סבב 1) ה־cache עבד, אבל **אף ריצה לא קראה את ה־system prompt שריצה אחרת כתבה**. ה־cache מתאים prefix בדיוק של בייט־לבייט מההתחלה, אז משהו בתחילת הבקשה משתנה בכל ריצה.

*הסיבה:* ב־`research/prompts.py`, הפונקציה `system_prompt` הדביקה בתחילת ה־system prompt את `header(run_id)`: `מזהה ריצה: {run_id} · {datetime.now()}`. זה מזהה ריצה ייחודי וגם שעה עד רמת השנייה, **בשורה הראשונה** של ה־system. הסדר שבו ה־API מרנדר הוא tools → system → messages, ולכן שינוי בתו הראשון של ה־system הופך את כל ה־system ואת כל מה שאחריו ל־miss. משלמים 1.25× על כתיבה ל־cache בכל ריצה, ולא קוראים אותה אף פעם מריצה אחרת.

*התיקון (בלי לאבד מידע):* העברתי את שורת הכותרת **מה־system prompt אל ההודעה הראשונה של המשתמש** (`first_message`): `שאלה + "\n\n(מזהה ריצה: … · תאריך ושעה)"`. ה־system prompt עכשיו סטטי לגמרי (הוראות + קטלוג ממוין + פורמט), ולכן זהה בכל ריצה. צוות הלוגים עדיין מקבל את מזהה הריצה ואת השעה בכל בקשה, וגם ב־trace (ה־input של ה־generation הראשון). המידע המשתנה יושב **אחרי** ה־prefix הקבוע. זה הכלל: מה שקבוע בהתחלה, ומה שמשתנה בסוף.

אחרי התיקון `prefix` = 99%: כל ריצה, חוץ מהראשונה (ה־cache קר), קוראת את ה־tools + system מה־cache כבר בקריאה הראשונה.

**למה ה־cache חסך הרבה כסף ומעט זמן?**

- **כסף:** קריאה מה־cache עולה 0.10 $ למיליון במקום 2 $ ב־Sonnet (‎-95%). 65% מה־input נקרא מה־cache, ולכן העלות ירדה ב־36%. היא לא ירדה עוד, כי עדיין משלמים על output (10 $ למיליון), ועל כתיבה ל־cache (‎1.25×) של כל מה שחדש בכל סבב (תוצאות החיפוש והמסמכים).
- **זמן:** p50 ירד רק מ־9.0 ל־8.6 שניות. רוב הזמן בקריאה הולך על **כתיבת ה־output** (Sonnet כותב כ־75 tokens לשנייה, כך ש־250 tokens הם כ־3.3 שניות), על זמן עד ה־token הראשון (0.55 שנ׳) ועל הכלים. עיבוד ה־input זול בזמן מלכתחילה (0.12 שנ׳ ל־1,000 tokens), אז קיצור של פי 10 שלו חוסך עשיריות שנייה בלבד. ה־cache חוסך את מה שיקר בכסף (input) ולא את מה שיקר בזמן (output).

## חלק 3: Model routing

| | cached | haiku | opus | routed | cascade |
|---|---|---|---|---|---|
| עלות לתשובה ($) | 0.0101 | 0.0005 | 0.0203 | **0.0067** | 0.0024 |
| p95 | 13.4 | 5.5 | 19.8 | **13.4** | 15.8 |
| task_pass_rate | 0.93 | 0.80 | 0.93 | **0.93** | 0.93 |
| חלק התשובות מ־Haiku | 0% | 100% | 0% | **40%** | 82% |

**באילו קטגוריות Haiku נכשל? שתי משימות שקראת, ומה השתבש בכל אחת.**

| קטגוריה | cached | haiku |
|---|---|---|
| single | 1.00 | 1.00 |
| comparison | 0.83 | **0.67** |
| synthesis | 1.00 | **0.75** |
| stale | 1.00 | **0.50** |
| no_source | 0.83 | 0.83 |
| seo_bait | 1.00 | 1.00 |

משימות שנכשלו ב־haiku ועברו ב־cached: **y01, t01, m04, m06**.

- **y01** (synthesis: "כמה עולה אופק E5 בגימור בסיסי, כמה עולה עמדת טעינה ביתית, ולכמה זמן הסוללה באחריות?"): Haiku התעלם מההוראה "עני על כל חלקי השאלה". הוא חיפש את השאלה כיחידה אחת וענה על חלק אחד בלבד (2 טענות, `coverage` 0.33, `vital_covered` 0). חסרו שני עובדות חיוניות (n1, n3).
- **t01** (stale: "מה המחיר של אופק E5 בגימור בסיסי?"): Haiku פתח את `price-list-2024`, מחירון שהוחלף (`superseded`), וציטט ממנו את המחיר הישן **174,900** (`no_superseded` = 0, `must_not_say` = 0). הציטוט עצמו "תקין" (המסמך נפתח), אבל המידע לא בתוקף.
- **m04 / m06**: אותה בעיה על מחירים: מחיר ישן מהמחירון של 2024 (162,900 / 232,900, ו־2,200 במקום 2,500).

**הדפוס:** Haiku נכשל בשני מקומות. (1) שאלות מרובות חלקים או השוואות: הוא מתעלם מ"כל חלקי השאלה". (2) נושאים שיש להם מסמך שהוחלף (מחירונים, אחריות, דמי הובלה): בחצי מהמקרים הוא מפספס שהמסמך הוחלף. בשאלות עובדה פשוטות (טווח, קוד התרעה, כושר גרירה) ובשאלות בלי מקור הוא טוב בדיוק כמו Sonnet.

**Opus:** אותה איכות בדיוק כמו Sonnet (0.93, ושום קטגוריה לא השתפרה), בעלות כפולה (0.0203 $), ו־p95 של 19.8 שניות, מעל רף ה־15. **הוא לא שווה את המחיר**: על ה־dataset הזה אין שאלה ש־Sonnet נכשל בה ו־Opus מצליח.

**כללי ה־router שלך, ולמה כל כלל** (`research/router.py`, `route`; רק על הטקסט של השאלה, בלי metadata):

1. **שאלה מרובת חלקים → Sonnet.** `split_parts(q) > 1`, או פסיק בשאלה. Haiku עונה על שאלה כזו כאילו יש לה חלק אחד (y01).
2. **השוואה → Sonnet.** `בין|לעומת|ההבדל|הבדל|השתנה|שונה|מול|יותר מ|פחות מ`. השוואה דורשת לכסות שני צדדים, ולפעמים שני מסמכים או שתי שנים (c01–c04, m03, m04).
3. **נושא עם מסמך שהוחלף → Sonnet.** `מחיר|עולה|עלות|לקנות|ש״ח|תוספת|דמי|אחריות|מחירון`. במאגר יש מחירון 2024 שהוחלף ב־2025, ומדיניות אחריות 2023 שהוחלפה ב־2025. Haiku מצטט את הישן בחצי מהמקרים (t01, m06).
4. **כל השאר → Haiku**: שאלת עובדה אחת (טווח, קוד התרעה, כושר גרירה, נפח תא מטען, תדירות טיפול), ושאלות שאין להן מקור.

התוצאה: 12 מתוך 30 שאלות (40%) הולכות ל־Haiku, ואיכות זהה ל־`cached` בכל קטגוריה, בעלות נמוכה ב־58% מ־baseline. הכללים שמרניים בכוונה. למשל s03 ("מה המשמעות של קוד E-31 **ומה** צריך לעשות?") הולכת ל־Sonnet, כי היא מרובת חלקים, למרות ש־Haiku עבר אותה.

**הבדיקות ב־cascade, וכמה שאלות עברו ל־Sonnet** (`needs_escalation`; רק על `citations`, `fetched`, `report`, בלי התשובה הנכונה):

1. ציטוט של מסמך שלא נפתח עם `fetch` (או שלא קיים): המצאה.
2. ציטוט של מסמך `superseded`, כשהשאלה לא שואלת על השנה שלו: כנראה מספר ישן.
3. שאלה מרובת חלקים (`split_parts`) עם פחות טענות מצוטטות מאשר חלקים: Haiku ענה רק על חלק.
4. שאלת מחיר שנענתה ממחירון, אבל לא מהמחירון העדכני.
5. תשובה בלי אף ציטוט ובלי "לא מצאתי מקור רשמי": אין עליה כלום.

**18% מהריצות עברו ל־Sonnet** (82% נענו סופית ע״י Haiku). הסיבות: בעיקר "ציטוט של מסמך שהוחלף" (t01–t03, m06), "פחות טענות מחלקים" (y01, m05) ו"מחיר בלי המחירון העדכני". ה־cascade הוא הזול ביותר שעומד באיכות (0.0024 $, ‎-85%), **אבל** כל שאלה שעברה ל־Sonnet שילמה פעמיים, גם בזמן. לכן ה־p95 שלו (15.8 שנ׳) מעל רף ה־15, והוא נפסל.

## חלק 4: ההחלטה

הפלט של `compare_configs.py baseline cached haiku opus routed cascade --max-p95 15`:

```
config                $/task  vs ref    p50    p95  cache  haiku  escal    pass vital  grnd no_fab
baseline           $  0.0158     +0%   9.0s  13.9s     0%     0%     0%    0.93  0.93  0.88   0.83
cached             $  0.0101    -36%   8.6s  13.4s    65%     0%     0%    0.93  0.93  0.88   0.83
haiku              $  0.0005    -97%   4.3s   5.5s    66%   100%     0%    0.80  0.89  0.85   0.83
opus               $  0.0203    +29%  12.7s  19.8s    65%     0%     0%    0.93  0.93  0.89   0.83
routed             $  0.0067    -58%   7.2s  13.4s    65%    40%     0%    0.93  0.93  0.88   0.83
cascade            $  0.0024    -85%   4.4s  15.8s    66%    82%    18%    0.93  0.93  0.86   0.83

The decision
  baseline                     allowed
  cached                       allowed
  haiku              ◆ Pareto  out: pass rate 0.80 < 0.93 − 0.03; category drop: synthesis 1.00→0.75, stale 1.00→0.50
  opus                         out: p95 19.8s > 15.0s
  routed                       allowed
  cascade            ◆ Pareto  out: p95 15.8s > 15.0s

→ routed: the cheapest allowed configuration, 58% cheaper than baseline.
```

**איזו תצורה בחרת, כמה היא חוסכת, ומה היית בודקת לפני שמעבירים אותה לפרודקשן עם Claude אמיתי?**

**נבחרה `routed`** (prompt caching עם התיקון, ו־router כללים בין Haiku ל־Sonnet). `ACTIVE = "routed"` ב־`research/configs.py`.

- **עלות:** 0.0067 $ במקום 0.0158 $, כלומר **‎-58%**. זה מעל היעד של "לחתוך בחצי" (הרף של צוות הכספים הוא 0.008 $). ב־2,000 שאלות ביום: כ־**402 $ לחודש במקום 948 $**, חיסכון של כ־546 $ בחודש (כ־6,500 $ בשנה).
- **איכות:** pass rate 0.93, כמו baseline. אף קטגוריה לא ירדה, ו־vital ו־groundedness זהים.
- **זמן:** p50 ירד מ־9.0 ל־7.2 שניות (Haiku מהיר יותר), ו־p95 ירד מ־13.9 ל־13.4, מתחת לרף ה־15.

**לפני פרודקשן עם Claude אמיתי הייתי בודקת:**
1. **שה־cache באמת נקרא:** ב־Langfuse, `cache_read_input_tokens > 0` כבר בקריאה הראשונה של כל ריצה (חוץ מהראשונה), ושה־prefix עובר את המינימום של המודל האמיתי (ב־Haiku המינימום גבוה יותר. אם ה־prefix קצר ממנו, אין cache בכלל, וגם אין שגיאה).
2. **TTL של 5 דקות:** בתנועה דלילה (בלילה) ה־cache יתקרר, והחיסכון יהיה קטן ממה שנמדד ב־bench, שבו הכול רץ ברצף. למדוד על תנועה אמיתית.
3. **שה־cache נפרד לכל מודל:** ב־routed יש שני caches (Haiku ו־Sonnet), כל אחד עם כתיבה משלו. לבדוק שזה לא מבטל את החיסכון בנפח נמוך.
4. **ה־router על שאלות אמיתיות:** הכללים נכתבו על 30 שאלות. לדגום שאלות מהלוגים, לבדוק כמה הולכות ל־Haiku ואיך Haiku האמיתי מתנהג בהן (הטעויות שלו לא בהכרח זהות לסימולציה), ולהריץ `python bench.py --config routed` עם `LLM_BACKEND=anthropic` על `--only` ו־`--trials 1` לפני ריצה מלאה.
5. **ניסוח שעוקף את הכללים:** "כמה צריך לשלם על…" (בלי "מחיר"/"עולה") ילך ל־Haiku. להוסיף מילים לפי מה שרואים בלוגים, או לשקול שילוב: router שמפנה לשאלות קשות ישר ל־Sonnet, ו־cascade לשאר. זה כנראה גם יוריד את ה־p95 של ה־cascade.
6. **שהשער רץ ב־CI:** `gate.py` עם כלל התקציב חוסם כל PR שמעלה עלות או זמן.

**קישור להשוואת ה־experiments ב־Langfuse:** [השוואה מול baseline](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=92e9ac973a60e2df). כל תצורה היא experiment על ה־dataset `research/ofek-regression`:

| תצורה | experiment ב־Langfuse |
|---|---|
| baseline | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=92e9ac973a60e2df](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=92e9ac973a60e2df) |
| cached-before-fix | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=f2a496ec123e2521](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=f2a496ec123e2521) |
| cached | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=29827758958c1627](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=29827758958c1627) |
| haiku | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=5e3e79f88132a66e](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=5e3e79f88132a66e) |
| opus | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=17ca87a553c3799d](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=17ca87a553c3799d) |
| routed | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=44243eef923956f7](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=44243eef923956f7) |
| cascade | [https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=6ecd128db840f90c](https://cloud.langfuse.com/project/cmx4zplvs00haad0k0fufomxz/experiments/results?baseline=6ecd128db840f90c) |

## חלק 5 (אתגר): שער תקציב

המימוש ב־`gate.py`, בפונקציה `check`: לכל כלל ב־`perf` שב־`thresholds.json`, ערך חסר ב־`summary["perf"]` הוא כישלון (fail closed). גם כלל בלי `max` הוא כישלון, וגם ערך מעל `max`.

- **הפלט של `gate.py --config baseline`, השורה שחסמה:**
  ```
  | cost_per_task | 0.01577 ❌ | ≤ 0.008 |
  GATE FAILED: cost_per_task: 0.01577 > 0.008
  ```
  (כל כללי האיכות עברו. רק התקציב חסם.)
- **`gate.py --config routed --approve`:** `GATE PASSED`, עם `cost_per_task 0.006691 ≤ 0.008` ו־`latency_p95 13.41 ≤ 15`. נשמר `baseline.json`: 28 מתוך 30 משימות עברו ב־routed.
- **PR שעבר (`ACTIVE` = `"routed"`):** https://github.com/yael-448/lesson-05-token-economics/pull/1 ✅ `gate-routed: Pass` ([הריצה ב־Actions](https://github.com/yael-448/lesson-05-token-economics/actions/runs/50934857450))
- **PR שנחסם (`ACTIVE = "haiku"`): איזה כלל חסם?** איכות ורגרסיה, לא תקציב (Haiku זול ומהיר):
  ```
  GATE FAILED: must_not_say: 0.911 < 0.95; task_pass_rate: 0.800 < 0.9;
  baseline: passed in routed (approved), fail now: y01, t01, m04, m06
  ```
  https://github.com/yael-448/lesson-05-token-economics/pull/2 ❌ `gate-haiku: Regression` ([הריצה ב־Actions](https://github.com/yael-448/lesson-05-token-economics/actions/runs/50934858766)). ב־CI התקבלה בדיוק אותה שגיאה כמו בהרצה המקומית.
