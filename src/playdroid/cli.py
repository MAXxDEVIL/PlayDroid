import argparse
import json
import sys

from .apk import process_apk
from .runner import run
from .runtime import Failure, execute, spawn_session, start


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failure(2, "invalid_input", "Invalid arguments. See playdroid --help.")


def preview(data, stream):
    print(f"{data['filename']} ({data['size']} bytes)", file=stream)
    print(f"ABIs: {', '.join(data['abis']) or 'none detected'}; baseline: {data['baseline']}", file=stream)
    for warning in data["warnings"]:
        print(warning, file=stream)


def main(argv=None, runner=run, spawn=spawn_session):
    argv = sys.argv[1:] if argv is None else argv
    parser = Parser(prog="playdroid", allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("doctor", "Check host and Waydroid status"),
        ("list", "List installed Android apps"),
        ("play", "Request launch by exact package ID"),
        ("start", "Start or reuse a session; keep this terminal open"),
        ("inspect", "Inspect a local standalone APK offline"),
        ("install", "Preview and confirm one local APK"),
        ("gui", "Open the optional desktop library"),
    ):
        sub = commands.add_parser(name, help=description, allow_abbrev=False)
        sub.add_argument("--json", action="store_true", help="Emit one JSON object")
        if name == "play":
            sub.add_argument("package", metavar="PACKAGE")
        if name in ("inspect", "install"):
            sub.add_argument("filename", metavar="FILE.apk")
        if name == "install":
            sub.add_argument("--yes", action="store_true", help="Explicitly approve this installation")

    data = {}
    child = None
    try:
        args = parser.parse_args(argv)
        if args.action == "gui":
            try:
                from .gui import launch
            except ImportError:
                raise Failure(3, "missing_gui", "Install desktop support: python -m pip install -e '.[gui]'")
            launch()
            code, message = "closed", "Library closed."
        elif args.action == "start":
            child = start(data, runner, spawn)
            code, message = "ready", "Session ready."
            if child is not None:
                message += " Keep this terminal open while the starter runs."
        elif args.action in ("inspect", "install"):
            def confirm(info):
                preview(info, sys.stderr)
                if args.yes:
                    return True
                if args.json or not sys.stdin.isatty():
                    return False
                print("Install this APK? [y/N] ", end="", file=sys.stderr, flush=True)
                return sys.stdin.readline().strip().lower() in ("y", "yes")

            code, message = process_apk(args.action, args.filename, data, runner, confirm)
        else:
            code, message = execute(args.action, getattr(args, "package", None), data, runner)
        status = 0
    except Failure as exc:
        status, code, message = exc.exit_code, exc.code, str(exc)
    except KeyboardInterrupt:
        status, code, message = 2, "interrupted", "Interrupted. Check runtime state before retrying."

    if "--json" in argv:
        print(json.dumps(dict(schema_version=1, ok=status == 0, code=code, data=data, message=message)))
    else:
        if "filename" in data and args.action == "inspect":
            preview(data, sys.stdout)
        if "architecture" in data:
            for key, value in data.items():
                print(f"{key}: {value if value is not None else 'unknown'}")
        for app in data.get("apps", []):
            print(f"{app['label']}\t{app['package']}")
        print(message, file=sys.stderr if status else sys.stdout)
    if child is not None:
        sys.stdout.flush()
        try:
            child.wait()
        except KeyboardInterrupt:
            return 130
    return status
