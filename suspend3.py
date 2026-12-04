
import json
import subprocess

projects = {
    "POSTGRES": "deploy/postgres/compose.yaml",
    "KAFKA": "deploy/kafka/compose.yaml",
}

for project, compose_file in projects.items():
    print(f"\n===== {project} CONFIGURATION =====")

    result = subprocess.run(
        ["docker", "compose", "-f", compose_file, "config", "--format", "json"],
        capture_output=True,
        text=True,
        check=True,
    )
    config = json.loads(result.stdout)

    for name, service in config.get("services", {}).items():
        print(f"\nSERVICE: {name}")
        print("restart:", service.get("restart", "default"))
        print("stop_grace_period:", service.get("stop_grace_period", "default"))
        print("depends_on:", service.get("depends_on", {}))

        health = service.get("healthcheck", {})
        if health:
            print("healthcheck:",
                  {k: health.get(k) for k in
                   ("interval", "timeout", "retries", "start_period")
                   if k in health})

        for volume in service.get("volumes", []):
            print("mount:",
                  volume.get("type"),
                  volume.get("source"),
                  "->", volume.get("target"),
                  "read_only=", volume.get("read_only", False))

