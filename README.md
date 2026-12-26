# PakkaCode

**Your code works. Can you explain it?**

AI can write any lab program, so a correct submission no longer shows that a student understands it. A teacher with 60 students has no time for 60 vivas. PakkaCode gives each student a short viva on the exact Python function they submitted, and shows the teacher whose code works but is not understood yet.

It is not an AI detector. It never asks who wrote the code, only whether the student understands it.

## How it works

1. The teacher sets a problem with a few tests and shares a link.
2. The student submits a function. Once the viva starts, the code is locked.
3. PakkaCode asks about seven questions made from that code.
4. The teacher sees tests passed next to understanding, and what to ask each student in person.

| Question | Example | How the answer is known |
|---|---|---|
| Find the bug | We changed one line. Which one? | Both versions are run to confirm the result differs |
| Predict | What does this call return? | The call is run |
| Trace | What is `low` after line 9 runs for the second time? | Every variable is recorded at every step |
| Change | If `<` became `<=`, what would come back? | The change is made and run |
| Choose inputs | Write a call that makes line 11 run | Whatever the student writes is run |
| Explain | What goes wrong if line 7 is deleted, and why? | The line is deleted and the code run; a person judges the words |

Every scored answer comes from running the code, not from a language model.

There is also a practice mode, a link to challenge a friend on your own code, and an offline lab mode. The student screens are in English, Hindi and Telugu.

## Run it

You need Python 3.13 or later and a current browser.

```
git clone https://github.com/KoduruChandrasekhar/GyanSetu
cd GyanSetu
pip install -r requirements.txt
python -m uvicorn app:app --app-dir server --port 8000
```

Open http://localhost:8000. To see the teacher's side straight away, choose **For teachers**, then **Open a sample class** (12 fictional students).

The first visit needs internet, because the browser downloads Python (Pyodide) and the fonts. After that, practice and challenges work offline.

### Optional: AI feedback on explanations

Without this, a student's explanation simply goes to the teacher. With it, Claude comments on the explanation and asks one follow-up question. It never changes the score.

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

After `ant auth login`, also set `ANTHROPIC_PROFILE` to your profile name (usually `default`). This uses paid API credits.

| Variable | Default | Purpose |
|---|---|---|
| `DATA_DIR` | `data` | Where the SQLite database is kept |
| `PAKKACODE_MODEL` | `claude-opus-5-6` | Model used for feedback |
| `AI_DAILY_LIMIT` | `300` | AI reviews per day, in total |
| `AI_VISITOR_LIMIT` | `20` | AI reviews per day, per visitor |

## Tests

```
pip install -r requirements-dev.txt
bash tests/run_all.sh
```

This runs the engine and server tests, and checks that all three languages have the same text keys. The last check needs Node.js.

## How it is built

| Folder | What is in it |
|---|---|
| `engine/` | One Python file, standard library only. Makes the questions and marks them. The same file runs in tests and in the browser. |
| `server/` | FastAPI and SQLite. Stores assignments and answers. |
| `web/` | Plain JavaScript modules with no build step. Student code runs in a Web Worker through Pyodide. |
| `tests/` | Engine, server and translation tests. |

**Student code never runs on the server.** It runs in the student's browser, and again in the teacher's.

**Scores from students are not trusted.** The server picks the questions' random seed only after the code is locked, and each answer can be sent once. The teacher's browser rebuilds the viva and marks it again. If the student's browser claimed a different score, the teacher sees that.

## Limits

- Python functions only, up to 8,000 characters, without `input()` and with a short list of allowed imports.
- A student working alone could get help with the answers, so it works best in a supervised lab.
- Six scored questions are a starting point for a conversation, not a grade.
- It has not been tried with a real class yet, and the live AI feedback has not been tested with a real key.
- The Hindi and Telugu text still needs review by fluent speakers.

## Privacy

There are no accounts. The server stores each student's name, roll number, code, answers and explanation until the teacher deletes the class. The teacher's results link contains the key to the class, so keep it private. If a student answers by voice, some browsers send the audio to the browser's maker to turn it into text; typing avoids this. If AI feedback is on, the code and the explanation are sent to Anthropic, without the student's name or roll number.
