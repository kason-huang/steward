"""Run a migrated kitchen episode through a real Firefox Console and save the World verdict."""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import socket
import subprocess
import time
from urllib.request import Request, urlopen


PROMPTS = {
    "open-cabinet": "请打开目标柜子的两扇门。",
    "load-dishwasher": "请把台面上的杯子和碗都放稳在洗碗机的上层搁架上，确认两件都在上层搁架上，再关门。",
    "store-leftovers-in-bowl": "请把鸡腿和红薯放进同一个碗里，然后把装好剩菜的碗放进冰箱。",
    "prepare-coffee": "请从柜子里拿出马克杯，放到咖啡机出液口下，再按启动按钮。",
}


def request(url, data=None, method=None):
    body = None if data is None else json.dumps(data).encode()
    with urlopen(Request(url, data=body, method=method, headers={"Content-Type": "application/json"}), timeout=60) as r:
        return json.load(r)


def wait_for(predicate, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(.5)
    raise TimeoutError(f"Timed out waiting for {predicate.__name__}")


def exercise(browser, console, scene, message, output, timeout):
    def js(script, *args):
        return request(browser + "/execute/sync", {"script": script, "args": args})["value"]

    def chat():
        return request(console + "/console/chat")

    request(console + "/wca/episode", {"action": "load", "scenario": "robocasa365-" + scene, "appearance": "textured"})
    request(browser + "/url", {"url": console + "/console"})
    wait_for(lambda: js("""const b = document.querySelector('[data-target="robot"]');
        if (!b || b.disabled) return false; b.click(); return true;"""))
    boundary = max((m["id"] for m in chat()["messages"]), default=0)
    wait_for(lambda: js("""const p = document.querySelector('#skillConfig'), b = document.querySelector('#chatReset');
        if (b.disabled || ![...p.options].some(o => o.value === 'kitchen-hybrid')) return false;
        p.value = 'kitchen-hybrid'; document.querySelector('#orchestrationRule').value = 'policy-first';
        b.click(); return true;"""))

    def new_session():
        info = chat()
        robot = info["agents"]["robot"]
        return (robot.get("skillConfigId") == "kitchen-hybrid" and robot.get("orchestrationRuleId") == "policy-first"
                and not robot.get("sessionId") and any(m["id"] > boundary and m["agent"] == "robot" and
                m["role"] == "system" and "已开始新的" in m["text"] for m in info["messages"]))

    wait_for(new_session)
    js("document.querySelector('#chatInput').value=arguments[0]; document.querySelector('#chatSend').click()", message)
    idle_since = None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        info = chat()
        robot = info["agents"]["robot"]
        goal = request(console + "/wca/goal")["goal"]
        output.joinpath("chat.json").write_text(json.dumps(info, ensure_ascii=False, indent=2))
        output.joinpath("goal.json").write_text(json.dumps(goal, indent=2))
        idle = not (robot["busy"] or robot.get("revising") or robot.get("taskActive") or robot.get("policyJob"))
        if idle and robot.get("sessionId"):
            if idle_since is None:
                idle_since = time.monotonic()
            if time.monotonic() - idle_since >= (6 if goal["complete"] else 45):
                job = robot.get("lastPolicyResult")
                state = request(console + "/console/state")
                motion = state["robots"]["w:robot-1"]["motion"]
                if goal["complete"] and (motion["state"] != "ready" or not job or
                        job.get("state") != "returned" or job.get("skillId") != "kitchen_manipulation"):
                    time.sleep(1)
                    continue
                result = {"skillConfigId": robot["skillConfigId"], "orchestrationRuleId": robot["orchestrationRuleId"],
                          "sessionId": robot["sessionId"], "motion": motion, "job": job, "goal": goal}
                output.joinpath("result.json").write_text(json.dumps(result, indent=2))
                output.joinpath("console.png").write_bytes(base64.b64decode(request(browser + "/screenshot")["value"]))
                return goal["complete"]
        else:
            idle_since = None
        time.sleep(1)
    raise TimeoutError(f"World did not settle within {timeout} seconds")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", choices=PROMPTS)
    parser.add_argument("--console-url", required=True, help="Console base URL of the episode to replace")
    parser.add_argument("--output", type=Path, required=True, help="New directory for this attempt")
    parser.add_argument("--message", help="Operator message; defaults to the scene’s Chinese task instruction")
    parser.add_argument("--timeout", type=float, default=2400)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    driver = f"http://127.0.0.1:{port}"
    with (args.output / "webdriver.log").open("w") as log:
        proc = subprocess.Popen(["geckodriver", "--port", str(port)], stdout=log, stderr=subprocess.STDOUT)
        browser = None
        try:
            def ready():
                if proc.poll() is not None:
                    raise RuntimeError("geckodriver exited during startup")
                try:
                    return request(driver + "/status")["value"]["ready"]
                except OSError:
                    return False

            wait_for(ready)
            options = {"browserName": "firefox", "moz:firefoxOptions": {"args": ["-headless"]}}
            browser = driver + "/session/" + request(driver + "/session", {"capabilities": {"alwaysMatch": options}})["value"]["sessionId"]
            request(browser + "/window/rect", {"width": 1550, "height": 1500})
            passed = exercise(browser, args.console_url.rstrip("/"), args.scene, args.message or PROMPTS[args.scene],
                              args.output, args.timeout)
            return 0 if passed else 1
        finally:
            try:
                if browser is not None:
                    request(browser, method="DELETE")
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
