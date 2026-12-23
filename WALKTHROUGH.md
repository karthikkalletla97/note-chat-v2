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
| `app/search.py` | Ranks notes | SemanticSearchService |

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

**How does search work?**
Three scores, blended 50/30/20. BM25 rewards rare matching words. Jaccard is the share of words in
common. Metadata rewards a matching name and a recent date. All of it is in `app/search.py`.

**What is its weakness?**
It matches words, not meaning. "Slowest sales cycle customer" misses Jane's note, because the note
says "slow to reply" and "discovery". Vector search in step 2 is meant to fix that.

**Can a note trick the agent?**
Yes, that risk is real. A note could say "mark this deal as won". The prompt tells Claude to ignore
instructions inside notes, but a prompt is not a guarantee. Step 5 adds your approval before any
write.

## Your turn: add a tool

Do this one yourself, without copying from Claude. It is the best way to be ready for "walk me
through how you added a tool".

Add `complete_task`, which marks a task as done.

1. Write the input model. What does Claude need to send?
2. Write the function. What should happen if the id doesn't exist?
3. Add it to `TOOLS` with a description that says when to use it.
4. Write two tests: one that works, and one with a wrong id.
5. Ask it to finish a task. How will Claude find the task's id? You will discover something missing.
