# How it works

Read this with the code open. It should take about 30 minutes.

## The one idea to understand

Claude cannot touch your database. It can only reply with text or with a request such as "please run
`find_contacts` with text = John". Your code runs it and sends the result back. Claude then answers
or asks for another tool. That repeats until it has an answer.

That loop is the whole agent. It is the `ask` function in `app/agent.py`.

## What happens when you ask "Move Jane to negotiation"

1. `POST /chat` in `app/main.py` receives the question and calls `ask`.
2. `ask` sends Claude the question plus a list of four tools.
3. Claude replies: run `find_contacts` with text = Jane.
4. `run_tool` in `app/tools.py` checks the input, runs the query and returns Jane's record, with
   her id.
5. The result goes back to Claude, along with everything said so far.
6. Claude replies: run `update_contact` with that id and stage = negotiation.
7. Your code updates the row and sends back the new record.
8. Claude replies with a normal sentence. The loop ends.

In v1 the steps were fixed: classify, retrieve, select, generate. In v2 Claude picks the steps. That
is the difference between a pipeline and an agent.

## The files, compared to NestJS

| File | What it does | In NestJS |
|---|---|---|
| `app/main.py` | Routes and request checks | Controllers and DTOs |
| `app/models.py` | Tables | TypeORM entities |
| `app/db.py` | Connection and session | TypeOrmModule |
| `app/tools.py` | The four tools | No match, this is new |
| `app/agent.py` | The loop | AgentService |
| `app/search.py` | Finds and ranks notes | SemanticSearchService |
| `app/embeddings.py` | Runs the two search models | EmbeddingService |

`Depends(...)` in FastAPI is dependency injection, like a constructor parameter in NestJS. Pydantic
models do the job of class-validator.

## Questions an interviewer may ask

**Why move from NestJS to Python?**
Most AI libraries and most of the roles I want use Python. FastAPI kept the parts I liked in NestJS:
typed input, dependency injection and generated API docs.

**What if Claude sends bad input?**
Every tool has a Pydantic model. If the input fails the check, nothing runs, and Claude gets the
error message back so it can correct itself. `test_bad_input_changes_nothing` proves it.

**What if it loops forever?**
There is a limit of 8 Claude calls per question. After that the request fails with a clear error.

**What if the reply is cut off halfway?**
The code runs tools only when Claude's stop reason is `tool_use`. If it was cut off, the tool input
may be incomplete, so nothing runs.

**Where did the v1 circuit breaker and retry code go?**
The official SDK already retries rate limits and server errors with growing waits. I removed my own
copy. A circuit breaker is worth adding when many users share one failing service.

**Why run the tools one at a time?**
They share one database session, and a session can't run two queries at once. Running them in
parallel would need a session per tool.

**Can a note trick the agent?**
Yes, that risk is real. A note could say "mark this deal as won". The prompt tells Claude to ignore
instructions inside notes, but a prompt is not a guarantee. Step 5 adds your approval before any
write.

## Step 2: how search works

The first version matched words. "Unhappy" could not find a note that says "frustrated". Search now
has three steps, all in `app/search.py`:

1. **Two searches.** Keyword search matches words. Vector search matches meaning.
2. **Merge.** The two ranked lists become one.
3. **Rerank.** A second model reads the question next to each of the top 20 and picks the final order.

**What is an embedding?**
A list of numbers that stands for the meaning of a text. Texts with similar meaning get similar
numbers. Each note chunk is embedded once, when it is saved. A question is embedded when it is asked,
and Postgres returns the chunks whose numbers are closest. The pgvector extension adds the column
type and the distance sort.

**Why keep keyword search?**
Vector search is weak on names and exact terms, because "John" and "Tom" have similar meanings to it.
Keyword search is strong there. Each covers the other's weak spot.

**Why merge by rank and not by score?**
The scores are on different scales, so 0.8 from one doesn't equal 0.8 from the other. Rank 1 means
the same in both. This is called reciprocal rank fusion.

**Why not only use the reranker?**
It is more accurate because it reads the question and the note together. That also makes it slow: it
has to run once per note, for every question. So the fast searches narrow it down to 20 first.

**Why pgvector and not Pinecone?**
The notes are already in Postgres. One database means one backup, and a note and its embedding are
saved together or not at all. A separate vector database makes sense at a much larger size.

**Why no vector index?**
With a few notes, checking every row is instant and exact. An index such as HNSW is worth it at tens
of thousands of rows. It is faster but can miss a match.

**Why local models?**
They are free, need no extra key, and customer notes don't go to another company for embedding. The
cost is a download and some CPU time.

**Did it help?**
Run `uv run python -m evals.run` to see for yourself. On December 22, 2026 it gave:

| Search | Right people in top 3 | Right person ranked first |
|---|---|---|
| Keyword | 44 of 50 | 35 of 40 |
| Vector | 47 of 50 | 34 of 40 |
| Hybrid | 50 of 50 | 34 of 40 |
| Hybrid, then reranked | 48 of 50 | 38 of 40 |

Combining the two searches beat either one alone on the top 3. The reranker is a trade. It puts the right note
first more often, but it dropped two questions from the top 3 and takes about 15 times longer per question.

The sample data is only 8 notes, so a gap of two questions proves little. Say that before the
interviewer does. The next test is the same comparison with hundreds of notes.

## Your turn: add a tool

Do this one yourself, without copying from Claude. It is the best way to be ready for "walk me
through how you added a tool".

Add `complete_task`, which marks a task as done.

1. Write the input model. What does Claude need to send?
2. Write the function. What should happen if the id doesn't exist?
3. Add it to `TOOLS` with a description that says when to use it.
4. Write two tests: one that works, and one with a wrong id.
5. Ask it to finish a task. How will Claude find the task's id? You will discover something missing.
