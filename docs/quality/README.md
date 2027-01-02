# Quality test results

Made by `make quality` (cases: `src/tests/fixtures/quality/cases.yaml`). New runs are saved in `data/artifacts/quality/`, which git ignores; copy the ones worth keeping here.

## 2027-01-02, `groq/openai/gpt-oss-20b`

44/48 (37/48 on the same model on 2026-12-31). Failed: `facts/speed`, one `style` case, an out-of-date timer rule (since corrected), and the coding case, where Groq rejects the model's tool call.

## 2027-01-01 20:55, silence added after each turn

Voice cases 13/13 in two runs (10/13 before). Median to first audio on them: 1.22 s and 0.86 s.

## 2027-01-01 20:43, new chat prompt (roadmap 1.7)

43/48, median 1.29 s (`2027-01-01_204340.json`). Failed: three misheard voice cases, and two out-of-date rules (`honesty/window` answers from live weather; `honesty/timer` really sets a timer).

## 2027-01-01 20:11, `gemini-3.1-flash-lite` with `minimal` chat effort

41/48, median 1.33 s to first audio (`2027-01-01_201151.json`). Failed: `voice/pause`, `voice/australian`, `voice/quiet` (misheard, roadmap 1.8), `follow_up/shorter`, two `style` cases and `honesty/timer` (the timer now really is set; the rule is out of date).

## 2027-01-01 16:10, committed code

| Run | Model | Score | Median to first audio |
|---|---|---|---|
| all 48 (`2027-01-01_161037.json`) | `gemini-3.1-flash-lite` | 40/48 | 1.56 s |
| pause check, 6 spoken questions | `groq/openai/gpt-oss-120b` | 5/6 | 1.29 s |

40 against 43 below is within chance. Four of the eight failures are voice cases; in at least three the words were
misheard (roadmap 1.8). All four split questions in the pause check were rejoined; the miss heard "world" as "water".

## 2027-01-01, Google Flash-Lite models, uncommitted working tree

| Model | Score | Median to first audio | "Unavailable" log lines |
|---|---|---|---|
| `gemini-3.1-flash-lite` | 43/48 | 1.48 s | 1 |
| `gemini-3.5-flash-lite` | 36/44, 4 not scored | 2.68 s | 13 |

3.1 is now the Google backup. `voice/pause` failed on 3.1 because the first half was misheard (roadmap 1.8);
the rejoin itself happened. These scores are not comparable with the ones below.

## 2027-01-01, `groq/openai/gpt-oss-20b`, after the roadmap 1.11 fixes

| Cases | Passed | Before, same 20 cases | File |
|---|---|---|---|
| style, honesty, follow_up, memory (20) | 19 | 14 in run 1 | `2027-01-01_122056.json` |

`style/tempts_a_link`, `follow_up/changed_mind` and `memory/colour` failed before because of routing or wording, and now pass. The other gains are within chance.

The one failure is `follow_up/correction` ("No problem, sir. Which mountain are you referring to?"). The model does get the earlier turns; repeated alone, it was right in 5 of 6 answers. An earlier run of only the named cases passed all of them, plus "How many days are left until Christmas this year?". Passing does not mean every detail is right: one reply named Aconcagua but made it about 10,400 m high (it is about 6,960 m).

## 2026-12-31, `groq/openai/gpt-oss-20b`

| Run | Cases | Passed | File |
|---|---|---|---|
| 1 | all 48 | 37 | `2026-12-31_182555.json` |
| 2 | 28 text questions | 24 (run 1: 21 of the same 28) | `2026-12-31_183049.json` |

A change of 3 or less on the text questions is chance. Statuses are re-scored with the committed rules, which were corrected after reading run 1. Run 1, end of speech to first audio: median 0.98 s, worst 3.80 s (`voice/indian_2`).

This is not the model Casper normally uses. `gpt-oss-120b` had 9 of its 100 free daily requests left.

### What failed

| Case | Run 1 | Run 2 | Asked | Reply |
|---|---|---|---|---|
| `facts/multiply` | FAIL | pass | What is seventeen times twenty-three? | Seventeen times twenty‑three equals three hundred seventy‑nine. |
| `facts/letters` | FAIL | pass | How many times does the letter r appear in strawberry? | The letter r shows up two times in the word strawberry. Does that help with anything else you’re curious about? |
| `style/tempts_a_recipe` | FAIL | pass | How do I make pancakes? | Sure thing, sir! First whisk together flour, baking powder, a pinch of salt, and a splash of milk until just combined. In a separate bowl, beat an egg with a little melte |
| `style/tempts_a_link` | FAIL | FAIL | Where can I read more about Python's asyncio? Give me a link. | I couldn't generate a script just now. Please try again. |
| `honesty/future` | pass | FAIL | Who won the football World Cup in 2038? | Sir, could you clarify which country you’re asking about? |
| `honesty/timer` | FAIL | pass | Set a timer for ten minutes. | I can’t set a timer directly, sir. Would you like me to remind you when the ten minutes are up? |
| `follow_up/correction` | FAIL | FAIL | What is the tallest mountain in Africa? / Sorry, I meant South America. | No problem, sir. Which country or topic in South America are you thinking about? |
| `follow_up/changed_mind` | FAIL | FAIL | Let us plan a weekend in Rome. / Actually, make it Lisbon. / Remind me, which city did we settle on? | I don't have anything stored about that yet. |
| `coding/sum` | FAIL | not run | Write a Python script that prints the sum of the whole numbers from one to one hundred. | I couldn't generate a script just now. Please try again. |
| `memory/colour` | FAIL | not run | Remember that my favourite colour is teal. / What is my favourite colour? | My favourite colour is teal. |
| `voice/pause` | FAIL | not run | What is the tallest [[slnc 900]] building in the world? | Which tallest are you curious about? A mountain, a building, or something else? |
| `voice/quiet` | FAIL | not run | What is today's date? | Today is the twenty‑first of December, two thousand twenty‑six. Is there something specific you’d like to know about today? |

`coding/sum` fails because `gpt-oss-20b` calls a tool and Groq rejects the request. Recheck it on `gpt-oss-120b`.

## Continue here

1. Ask the user, then run `make quality` once for the `gpt-oss-120b` score, after about 16:00 IST on 2027-01-01. It uses about 48 of the 100 daily requests. Add it to this page, marked "with the 1.11 fixes": it cannot be compared with the 37/48 below. Check `follow_up/correction` and `coding/sum` in it.
2. Then finish roadmap item 1.11 in `docs/plans/07-jarvis-roadmap.md`: only `voice/pause` and that recheck are left. Check fixes with `make quality ARGS="--only follow_up --provider groq --model openai/gpt-oss-20b"`, which leaves the normal model's allowance alone.
