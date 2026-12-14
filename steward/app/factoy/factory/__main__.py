"""Run a factory service or prepare a Steward simulation scene."""

import argparse
from pathlib import Path

from steward.factory.console import Console
from steward.factory.http import serve
from steward.factory.materials import Materials
from steward.factory.orders import Orders
from steward.factory.prompts import DEFAULT_HOME
from steward.factory.scene import DEFAULT_SCENE, build, read_config
from steward.net import call

DEFAULT_ROOT = Path("var/factory")


def main():
    parser = argparse.ArgumentParser(prog="python -m steward.factory")
    parser.add_argument("--config", type=Path, default=DEFAULT_SCENE)
    parser.add_argument("--data", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    scene = commands.add_parser("scene")
    scene.add_argument("--world-data", type=Path, required=True)
    scene.add_argument("--materials", help="Read existing stock balances when preparing a replacement episode")
    for command, port in (("console", 7480), ("orders", 7481), ("materials", 7482)):
        service = commands.add_parser(command)
        service.add_argument("--port", type=int, default=port)
        service.add_argument("--host", default="127.0.0.1")
        if command == "materials":
            service.add_argument("--empty", action="store_true", help="Do not seed materials from the scenario configuration")
        else:
            service.add_argument("--materials", default="http://127.0.0.1:7482")
        if command != "orders":
            service.add_argument("--orders", default="http://127.0.0.1:7481")
        if command == "console":
            service.add_argument("--robot-home", type=Path, default=DEFAULT_HOME)
            service.add_argument("--world", default="http://127.0.0.1:7400")
    args = parser.parse_args()
    config = read_config(args.config)
    if args.command == "scene":
        balances = None
        if args.materials:
            balances = {row["location_code"]: row["available_quantity"] for row in call("GET", args.materials + "/stock")}
        print(build(config, args.world_data, balances))
        return
    if args.data is None:
        args.data = Path("var/factory-inventory") if config["name"] == "inventory" else DEFAULT_ROOT
    args.data.mkdir(parents=True, exist_ok=True)
    match args.command:
        case "materials":
            service = Materials(args.data / "stock.sqlite3", [] if args.empty else config["slots"], args.orders)
        case "orders":
            service = Orders(args.data / "orders.sqlite3", config["delivery"]["code"], args.materials)
        case "console":
            service = Console(args.orders, args.materials, args.world, config, args.data / "sessions", args.robot_home)
    with serve(service.dispatch, args.port, args.host) as server:
        print(f"{args.command}: {server.url}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
