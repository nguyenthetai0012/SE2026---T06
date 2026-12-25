"""Local development and QA commands for the APP-05 Compose stack."""
import argparse
from pathlib import Path
import secrets
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / ".env"
COMPOSE = ROOT / "infrastructure/docker/compose.yml"
PROJECT = "app05-ngoc-qa"


def compose(*args, input_text=None, capture=False):
    command = [
        "docker", "compose",
        "--project-name", PROJECT,
        "--env-file", str(ENV),
        "-f", str(COMPOSE),
        *args,
    ]
    return subprocess.run(
        command,
        cwd=ROOT,
        input=input_text,
        text=True,
        capture_output=capture,
        check=True,
        timeout=600,
    )


def require_env():
    if not ENV.exists():
        raise ValueError("Missing .env. Run: python tools/scripts/dev.py init")

    values = dict(
        line.split("=", 1)
        for line in ENV.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    password = values.get("POSTGRES_PASSWORD", "")
    if not password or password.startswith("REPLACE_"):
        raise ValueError("POSTGRES_PASSWORD is missing or still a placeholder.")


def smoke():
    result = compose(
        "exec", "-T", "db",
        "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
        "-U", "app05_qa", "-d", "app05_qa",
        "-c", "SELECT 1",
        capture=True,
    )
    if result.stdout.strip() != "1":
        raise ValueError("PostgreSQL smoke test failed.")

    topic = "qa/smoke/" + str(uuid.uuid4())
    try:
        compose(
            "exec", "-T", "mqtt",
            "mosquitto_pub", "-h", "localhost",
            "-t", topic, "-m", "app05-smoke", "-q", "1", "-r",
            capture=True,
        )
        result = compose(
            "exec", "-T", "mqtt",
            "mosquitto_sub", "-h", "localhost",
            "-t", topic, "-C", "1", "-W", "5", "-q", "1",
            capture=True,
        )
        if result.stdout.strip() != "app05-smoke":
            raise ValueError("MQTT round-trip failed.")
    finally:
        compose(
            "exec", "-T", "mqtt",
            "mosquitto_pub", "-h", "localhost",
            "-t", topic, "-n", "-q", "1", "-r",
            capture=True,
        )

    print("PASS: PostgreSQL SELECT 1 and MQTT publish/subscribe.")
    print("NOTE: This smoke test does not verify the application API.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["init", "config", "up", "smoke", "status", "down",
                 "seed", "simulator"],
    )
    args, extra = parser.parse_known_args()

    if args.command != "simulator" and extra:
        parser.error("Unexpected arguments: " + " ".join(extra))

    if args.command == "init":
        try:
            with ENV.open("x", encoding="utf-8") as output:
                ENV.chmod(0o600)
                output.write(
                    "POSTGRES_PASSWORD=" + secrets.token_urlsafe(32)
                    + "\nMQTT_PORT=1883\n"
                )
            print("Created .env with a random password; secret not displayed.")
        except FileExistsError:
            print(".env already exists; leaving it unchanged.")
        return

    require_env()

    if args.command == "config":
        compose("config", "--quiet")
        print("PASS: Compose configuration is valid; secrets were not displayed.")
    elif args.command == "up":
        compose(
            "up", "-d", "--build", "--wait", "--wait-timeout", "180",
            "db", "mqtt", "backend", "worker", "frontend",
        )
        print("PASS: requested application services started.")
    elif args.command == "smoke":
        smoke()
    elif args.command == "status":
        compose("ps")
    elif args.command == "down":
        compose("down")  # Deliberately retain named volumes.
    elif args.command == "seed":
        print("WARNING: seed may update building/device names and enabled flags.")
        compose("run", "--rm", "--build", "seed")
    elif args.command == "simulator":
        if not extra:
            parser.error(
                "Simulator arguments required, e.g. "
                "simulator --mode normal --cycles 1"
            )
        compose("run", "--rm", "--build", "simulator", *extra)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(
            str(error) if isinstance(error, ValueError)
            else "FAIL: Docker command failed. Check Docker, services and configuration.",
            file=sys.stderr,
        )
        sys.exit(1)
