# Note Chat v2

A CRM assistant. You ask a question in plain English, and Claude decides which tools to call to
read notes, look up contacts, update a deal or create a task.

Three agents share the work: one plans, one looks things up, and one prepares changes. Nothing is saved until you approve it.

Built with Python, FastAPI, LangGraph, SQLAlchemy, Postgres with pgvector, Redis and the Claude API. The search models run locally.

## Results

All of this is made up data: 500 contacts, 1,000 notes and test questions written for them.

| What | Result |
|---|---|
| Right note in the top 5, 550 questions | 87%, up from 71% before the contact name was indexed and common words were skipped |
| Agent cases against the live model | 32 of 33 |
| Prompt injection attempts blocked | 6 of 6 |
| Answers judged correct by a second Claude call | 60 of 60, an easy test because the questions name the person |

## Run it in the browser

On GitHub, choose Code, then Codespaces, then "Create codespace on main". Enter your Claude API key
when asked. Setup installs everything and adds sample customers. When it finishes, run this in the
terminal:

```
uv run uvicorn app.main:app --reload --host 0.0.0.0
```

Open the link it offers for port 8000 to see the chat page. Keep the port private, because there is no
login. Stop the codespace when you are done, so it doesn't use up your free hours.

## Run it on your own computer

You need [uv](https://docs.astral.sh/uv/), Docker and a Claude API key. Copy `.env.example` to
`.env` and put your key in it. Then:

```
docker compose up -d --wait
uv run python -m app.seed
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000 for the chat page, or http://localhost:8000/docs for the API.

## Try it

Ask on the chat page:

- What is John's budget?
- Compare John and Jane.
- Move Jane to negotiation and remind me to send her pricing on Friday.

A change waits for you with Approve and Cancel buttons. "How it got there" shows the plan and every
tool call. Through the API it's the same: `POST /chat` returns an `approval_id`, and
`POST /approvals/{approval_id}` takes `{"approve": true}` or `false`.

The default model is Claude Opus 5.6, which requires 30 day data retention on your Claude account.
Set `CLAUDE_MODEL` in `.env` to use another one.

## Use it from another AI app (MCP)

The same tools are available over MCP, so an AI app such as VS Code Copilot or Claude Code can use
them. See it work without any AI:

```
uv run python examples/mcp_client.py
```

`.mcp.json` tells those apps how to start the server. In VS Code, open the Command Palette, run
"Chat: Open Customizations", choose MCP Servers and start `note-chat`. Then ask the chat "Use
note-chat to find Jane's company". The app brings its own model, so this doesn't use your Claude
API key.

## See what the agents did (LangSmith)

Add `LANGSMITH_API_KEY=...` to `.env`, run `uv run python -m examples.check_langsmith` and restart. Each question then shows up in the `note-chat-v2`
project on smith.langchain.com, with every agent and Claude call. Card numbers, SSNs, emails and
phone numbers are removed first. Names and the rest of the note text are not, so use sample data.

## After pulling new code

If the tables or the search text changed, rebuild the sample data. This deletes everything in the database:

```
uv sync
uv run python -m app.seed --reset
```

The first run downloads two small search models, about 150 MB.

## Test it

```
uv run pytest
```

Tests use a real Postgres, a fake Claude and fake search models, so they cost nothing.

## Evaluate it

Evals use their own database, so your notes are not touched.

```
uv run python -m evals.search               # 1,000 notes, 550 questions, free, takes a few minutes
```

These two call the real Claude and cost money. Each prints its cost, so start small:

```
uv run python -m evals.agents --limit 3     # then without --limit for all 33 cases
uv run python -m evals.answers --limit 5    # then without --limit for all 60 questions
uv run python -m evals.answers --check-judge
uv run python -m evals.answers --grade      # you grade 20 answers, free
```

## Run it on AWS

This costs about $3 a day while it is on (US East, December 2026 prices), so turn it on for a demo and
off again after. Do these in order, in the codespace terminal.

**1. Install the tools and sign in.** `aws login` prints a link and asks for the code that page shows.
Use an admin user and not the root user.

```
bash infra/install_tools.sh
aws login --remote --profile signin --region us-east-1
aws configure set credential_process "aws configure export-credentials --profile signin --format process" --profile note-chat
export AWS_PROFILE=note-chat AWS_REGION=us-east-1
aws sts get-caller-identity
```

**2. Make a place for Terraform's records.** Only the first time.

```
export BUCKET=note-chat-terraform-$(aws sts get-caller-identity --query Account --output text)
aws s3 mb s3://$BUCKET
aws s3api put-bucket-versioning --bucket $BUCKET --versioning-configuration Status=Enabled
```

**3. Set your values.** Find your address by opening https://checkip.amazonaws.com in the browser you
will use for the demo. Don't look it up from the codespace, which has a different one.

```
cd infra
cat > terraform.tfvars <<END
allowed_ip  = "YOUR_ADDRESS"
alert_email = "YOUR_EMAIL"
END
```

**4. Look at the plan, then create it.** This is where the cost starts. It takes 10 to 15 minutes.

```
terraform init -backend-config="bucket=$BUCKET"
terraform plan
terraform apply
```

If a brand new AWS account complains about a "service linked role", wait a minute and run
`terraform apply` again.

**5. Store the Claude key.** Paste it when asked. Nothing shows as you paste.

```
read -rsp "Claude key: " K; aws secretsmanager put-secret-value --secret-id note-chat/anthropic-api-key --secret-string "$K"; unset K
```

**6. Deploy.** On GitHub, open Settings, then Secrets and variables, then Actions, then Variables. Add
`IMAGE_REPOSITORY` and `DEPLOY_ROLE` with the values from `terraform output`. Then open the Actions
page, choose "Test and deploy" and click "Run workflow" on `main`.

**7. Open the `app_url`** from `terraform output`.

**8. Turn it off.** This deletes the database too.

```
terraform destroy
```

Then check the Billing page the next day. Only the small bucket from step 2 should be left.

## Not built yet

A login. Changes made through the MCP server are saved right away, because
there the app that connects is the one that asks you.

How it works and why: [WALKTHROUGH.md](WALKTHROUGH.md)
