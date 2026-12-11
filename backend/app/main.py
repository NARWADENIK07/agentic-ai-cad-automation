
import argparse
import json

from backend.app.core.environment_check import (
    run_environment_check,
)


def doctor(json_output: bool = False) -> int:
    """Run project environment diagnostics."""

    report = run_environment_check()

    if json_output:
        print(json.dumps(report, indent=4))
    else:
        print()
        print("=" * 55)
        print("       AGENTIC AI CAD AUTOMATION - DOCTOR")
        print("=" * 55)

        for check in report["checks"]:
            status = check["status"]
            symbol = "✓" if status == "PASS" else "✗"

            print(f"\n[{symbol}] {check['name']}")

            if "version" in check:
                print(f"    Version: {check['version']}")

            if "executable" in check:
                print(f"    Executable: {check['executable']}")

            if "path" in check:
                print(f"    Path: {check['path']}")

            print(f"    {check['message']}")

        print("\n" + "=" * 55)
        print(f"Final status: {report['status']}")
        print(
            f"Failed checks: {report['failed_checks']}"
            f"/{report['total_checks']}"
        )
        print("=" * 55)

    return 0 if report["status"] == "READY" else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Agentic AI CAD Automation CLI"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Check development environment",
    )

    doctor_parser.add_argument(
        "--json",
        action="store_true",
        help="Print diagnostic report as JSON",
    )

    args = parser.parse_args()

    if args.command == "doctor":
        raise SystemExit(doctor(json_output=args.json))


if __name__ == "__main__":
    main()
