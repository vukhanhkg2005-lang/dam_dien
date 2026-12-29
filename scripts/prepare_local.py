"""Create project-scoped Docker credentials once. Never read the chatbot .env."""
from pathlib import Path
from secrets import token_hex

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".local/phase5/runtime.env"


def prepare():
    ENV.parent.mkdir(exist_ok=True, parents=True)
    if ENV.exists():
        if not any(line.startswith("CATALOG_KEY=") for line in ENV.read_text().splitlines()):
            with ENV.open("a", encoding="utf8", newline="\n") as f:
                f.write("CATALOG_KEY=" + token_hex(32) + "\n")
        return
    password, redis = token_hex(32), token_hex(32)
    config = {
        "POSTGRES_PASSWORD": token_hex(32),
        "TRIP_PASSWORD": password,
        "REDIS_PASSWORD": redis,
        "GRAFANA_PASSWORD": token_hex(32),
        "CATALOG_KEY": token_hex(32),
        "DATABASE_URL": f"postgresql://trip_api:{password}@127.0.0.1:55432/dam_dien",
        "REDIS_URL": f"redis://:{redis}@127.0.0.1:56379/0",
    }
    with ENV.open("x", encoding="utf8", newline="\n") as f:
        f.writelines(f"{k}={v}\n" for k, v in config.items())
    ENV.chmod(0o600)


if __name__ == "__main__":
    prepare()
    print("Local credentials ready under .local/phase5/")
