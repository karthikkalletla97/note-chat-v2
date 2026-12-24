"""Find which LangSmith region your key belongs to, and save it in .env.  Free.

  uv run python -m examples.check_langsmith

LangSmith has separate servers per region. A key sent to the wrong one gets "403 Forbidden".
"""

from pathlib import Path

import httpx

from app.config import settings

REGIONS = {
    "US": "https://api.smith.langchain.com",
    "US on AWS": "https://aws.api.smith.langchain.com",
    "Europe": "https://eu.api.smith.langchain.com",
    "Asia Pacific": "https://apac.api.smith.langchain.com",
}
ENV_FILE = Path(".env")


def accepts(url: str, key: str) -> bool:
    try:
        response = httpx.get(
            f"{url}/sessions", params={"limit": 1}, headers={"x-api-key": key}, timeout=15
        )
    except httpx.HTTPError as error:
        print(f"  {url}: could not connect ({type(error).__name__})")
        return False
    print(f"  {url}: {response.status_code}")
    return response.is_success


def save(url: str) -> None:
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if not line.startswith("LANGSMITH_ENDPOINT=")]
    ENV_FILE.write_text("\n".join([*lines, f"LANGSMITH_ENDPOINT={url}"]) + "\n")


def main() -> None:
    key = settings.langsmith_api_key
    if not key:
        raise SystemExit("LANGSMITH_API_KEY is not in .env, or the file wasn't saved.")
    for region, url in REGIONS.items():
        if accepts(url, key):
            save(url)
            print(f"FOUND: your key is for {region}. Saved in .env, so restart the app.")
            return
    print("NOT FOUND: no region accepts this key. Create a new Personal Access Token and copy it.")


if __name__ == "__main__":
    main()
