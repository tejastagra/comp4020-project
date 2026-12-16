"""Guard Rubble only. Never print Fly responses or restart a stopped machine."""
import json
import os
import subprocess

APP = "rubble-tejastagra"
ORG = "tejas-tagra"


def fly(secret, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("FLY_")}
    env["FLY_API_TOKEN"] = os.environ[secret]
    if not env["FLY_API_TOKEN"]:
        raise RuntimeError("Missing Fly credential")
    try:
        return subprocess.check_output(
            [os.path.join(env["RUNNER_TEMP"], "flyctl"), *args],
            env=env, stderr=subprocess.PIPE, timeout=75, stdin=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError:
        raise RuntimeError("Fly command failed: " + " ".join(args[:2])) from None


def machine(command, *args):
    return fly("FLY_RUBBLE_CONTROL", "machine", command, *args, "-a", APP)


def machines():
    return json.loads(machine("list", "--json"))


def locked(m):
    config = m["config"]
    return config.get("restart", {}).get("policy") == "no" and all(
        s.get("autostart") is False for s in config["services"]
    )


def enforce(cents, fleet):
    if type(cents) is not int or cents < 0:
        raise ValueError("Invalid monthly usage")
    # The stop policy persists on Fly across runner and month changes.
    # Only a deliberate config change should restore automatic starts.
    if cents < 600 and not any(locked(m) for m in fleet):
        print("Usage under cutoff. No change.")
        return
    for m in fleet:
        if m["state"] != "stopped":
            machine("stop", m["id"], "--wait-timeout", "45s")
        if not locked(m):
            machine("update", m["id"], "--autostart=false", "--restart", "no",
                    "--skip-start", "--yes")
    if any(m["state"] != "stopped" or not locked(m) for m in machines()):
        raise RuntimeError("Could not confirm shutdown and restart lock")
    print("::warning::Rubble budget lock active. Manual reactivation required.")


def main():
    data = json.loads(fly("FLY_USAGE_READ", "billing", "--org", ORG, "--json"))
    if data["organization"] != ORG:
        raise RuntimeError("Unexpected billing organization")
    enforce(data["period"]["usage_cents"], machines())
    if data.get("unavailable"):
        raise RuntimeError("Fly returned incomplete billing information")


if __name__ == "__main__":
    main()
