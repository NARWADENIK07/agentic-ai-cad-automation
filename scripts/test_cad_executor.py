
from pathlib import Path

from cad_engine.executor.cad_executor import CADExecutor


PROJECT_ROOT = Path(__file__).resolve().parents[1]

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
    print("Log:", report["log_file"])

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
