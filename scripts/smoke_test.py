
import sys

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Running this file directly puts scripts/ on sys.path, not the project root.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cad_engine.executor.cad_executor import CADExecutor  # noqa: E402

MACRO_PATH = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "smoke_test.FCMacro"
)

MODEL_PATH = PROJECT_ROOT / "output" / "smoke_test.FCStd"


def main() -> None:
    executor = CADExecutor(timeout_seconds=120)

    print("Starting FreeCAD executor test...")

    report = executor.run_macro(MACRO_PATH)

    print("\nExecution report:")
    print("Status:", report["status"])
    print("Return code:", report["return_code"])
    print("Duration:", report["duration_seconds"], "seconds")
    # CADExecutor saves its JSON log under output/logs but does not return its path.
    print("Log:", report.get("log_file", "not recorded in report"))

    print("\nFreeCAD output:")
    print(report["stdout"])

    if report["stderr"]:
        print("\nFreeCAD errors:")
        print(report["stderr"])

    assert report["success"], "FreeCAD execution failed."
    assert "CAD_SMOKE_TEST_SUCCESS" in report["stdout"], (
        "Expected success marker was not found."
    )
    assert MODEL_PATH.is_file(), "FCStd model was not created."

    print("\nALL EXECUTOR TESTS PASSED")


if __name__ == "__main__":
    main()
