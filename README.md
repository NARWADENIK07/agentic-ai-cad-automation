# Agentic AI CAD Automation

An AI-powered CAD automation system that aims to convert natural-language engineering instructions into validated, editable 3D CAD models using FreeCAD, Python, and agentic AI.

The project is being developed incrementally, starting with a reliable CAD execution engine and progressing towards natural-language-to-CAD automation.

<p align="center">

**Project Status: beta `0.1.0-beta.1` (milestone M7)**

Start here: [Quick start](docs/user/QUICK_START.md) · [User guide](docs/user/USER_GUIDE.md) ·
[Troubleshooting](docs/user/TROUBLESHOOTING.md) · [Known limitations](docs/user/KNOWN_LIMITATIONS.md) ·
[Examples](examples/README.md) · [Changelog](CHANGELOG.md) · [Release checklist](docs/release/RELEASE_CHECKLIST.md)

> The sections below describe the project's first phase (the CAD execution engine) and are kept for history. The product
> today is a web app and desktop shell over an API, with an agent that plans, asks for approval, runs FreeCAD and validates
> the result independently. The docs linked above are current.

</p>

---

## Table of Contents

- [Project Overview](#project-overview)
- [Project Objectives](#project-objectives)
- [Current Implementation](#current-implementation)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Environment Setup](#environment-setup)
- [Running the Application](#running-the-application)
- [Supported CAD Operations](#supported-cad-operations)
- [Testing](#testing)
- [Development Roadmap](#development-roadmap)
- [Future Vision](#future-vision)

---

## Project Overview

Traditional CAD modelling requires users to manually create sketches, apply geometric constraints, generate 3D features, and configure model parameters.

This project aims to simplify that workflow through an AI-powered CAD automation system.

A user will eventually be able to provide an instruction such as:

> Create a rectangular mounting plate with four holes and a cylindrical support.

The system will interpret the instruction, generate structured CAD operations, validate the parameters, execute the operations using FreeCAD, and produce an editable CAD model.

### Proposed Workflow

```text
Natural Language Instruction
          |
          v
     AI Agent
          |
          v
   CAD Operation Plan
          |
          v
   Input Validation
          |
          v
    CAD Executor
          |
          v
    FreeCAD Engine
          |
          v
   Geometry Validation
          |
          v
   Generated CAD Model
          |
          v
   FCStd / STEP / STL
```

**Current development focus:** Building a dependable CAD execution engine before integrating the AI agent.

---

## Project Objectives

1. Develop a reusable FreeCAD execution engine.
2. Support programmatic creation of 2D sketches and 3D primitives.
3. Validate CAD operations using Pydantic.
4. Execute FreeCAD macros through a separate Python runtime.
5. Validate generated geometry.
6. Build automated integration tests.
7. Integrate Ollama-based natural-language understanding.
8. Develop an agentic workflow for multi-step CAD generation.
9. Provide a user-friendly interface for CAD automation.

---

## Current Implementation

The following components have been implemented and tested.

### 1. Environment Diagnostics

Implemented environment checks for essential application dependencies and FreeCAD availability.

Command:

```bash
python -m backend.app.main doctor
```

### 2. CAD Execution Engine

Implemented a reusable `CADExecutor` class.

Responsibilities:

- Locate the FreeCAD command-line executable.
- Execute FreeCAD macros in a separate process.
- Pass request arguments to macros.
- Capture standard output and errors.
- Handle execution timeouts.
- Record execution logs.

### 3. Operation Schema and Validation

Implemented Pydantic schemas for CAD operations.

Currently supported operation schemas:

| Operation | Parameters |
|---|---|
| Create Box | Length, width, height |
| Create Cylinder | Radius, height |
| Create Sphere | Radius |
| Create Cone | Base radius, height |
| Create Sketch | Name, plane, geometries |

Input validation includes:

- Positive dimension checks.
- Maximum dimension limits.
- Rejection of invalid sketch planes.
- Rejection of zero-radius circles.
- Rejection of zero-length lines.
- Rejection of invalid rectangle dimensions.
- Rejection of unexpected parameters.
- Rejection of empty sketches.

### 4. 3D Primitive Generation

Implemented FreeCAD macro-based creation of:

| Primitive | Implementation |
|---|---|
| Box | Implemented |
| Cylinder | Implemented |
| Sphere | Implemented |
| Cone | Implemented |

Generated models are checked for valid geometry and saved as FreeCAD documents.

### 5. 2D Sketch Generation

Implemented sketch creation using FreeCAD's Sketcher API.

**Supported sketch planes:**

- XY
- XZ
- YZ

**Supported geometry:**

| Geometry | Implementation |
|---|---|
| Line | Implemented |
| Circle | Implemented |
| Rectangle | Implemented |

Rectangle geometry is internally represented by four connected line segments.

The sketch engine currently supports creating sketches and adding geometry. Advanced geometric and dimensional constraints are planned for a subsequent development stage.

---

## System Architecture

A key architectural decision is the separation of the main application runtime from the FreeCAD runtime.

The main application and FreeCAD use different Python environments. Therefore, FreeCAD is executed as a separate process rather than imported directly into the main application's virtual environment.

```text
+--------------------------------------+
|          Main Python Application     |
|                                      |
|  Pydantic Schemas                    |
|  Operation Validators                |
|  CAD Operation Services              |
|  CAD Executor                        |
+------------------+-------------------+
                   |
                   | JSON Request
                   |
                   v
+--------------------------------------+
|          FreeCAD Command Process     |
|                                      |
|  FreeCAD Python Runtime              |
|  FreeCAD Macros                      |
|  Sketcher API                        |
|  Part Geometry API                   |
+------------------+-------------------+
                   |
                   v
+--------------------------------------+
|          CAD Model Output            |
|                                      |
|  FCStd Files                         |
|  Execution Reports                   |
|  Geometry Validation                 |
+--------------------------------------+
```

### Execution Flow

1. The application receives a structured CAD operation.
2. Pydantic validates the operation.
3. The operation service creates a temporary JSON request.
4. `CADExecutor` launches FreeCADCmd.
5. The corresponding FreeCAD macro processes the request.
6. FreeCAD generates the geometry.
7. The macro saves the CAD document and returns a structured result.
8. The operation service processes the result and cleans up the temporary request file.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main application and CAD automation |
| FreeCAD | CAD modelling engine |
| FreeCAD Python API | Programmatic CAD operations |
| OpenCASCADE | Geometric modelling kernel used by FreeCAD |
| Pydantic | Operation schema validation |
| Pytest | Automated testing |
| JSON | Communication between application and CAD macros |
| FastAPI | Planned backend API |
| Ollama | Planned local LLM integration |
| LangGraph | Planned agent orchestration |
| React | Planned frontend |
| Three.js | Planned 3D model visualization |

---

## Project Structure

```text
agentic-ai-cad-automation/
│
├── backend/
│   ├── __init__.py
│   └── app/
│       ├── __init__.py
│       ├── main.py
│       └── core/
│           ├── __init__.py
│           └── environment_check.py
│
├── cad_engine/
│   ├── executor/
│   │   ├── __init__.py
│   │   └── cad_executor.py
│   │
│   ├── operations/
│   │   ├── __init__.py
│   │   ├── create_box.py
│   │   ├── create_cylinder.py
│   │   ├── create_sphere.py
│   │   ├── create_cone.py
│   │   └── create_sketch.py
│   │
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── operation.py
│   │
│   ├── validators/
│   │   ├── __init__.py
│   │   └── operation_validator.py
│   │
│   └── macros/
│       ├── smoke_test.FCMacro
│       ├── create_box.FCMacro
│       ├── create_cylinder.FCMacro
│       ├── create_sphere.FCMacro
│       ├── create_cone.FCMacro
│       └── create_sketch.FCMacro
│
├── frontend/
│   └── src/
│       ├── components/
│       ├── viewer/
│       └── services/
│
├── configs/
├── scripts/
├── examples/
│
├── tests/
│   ├── test_create_box.py
│   ├── test_create_cylinder.py
│   ├── test_create_sphere.py
│   ├── test_create_cone.py
│   ├── test_create_sketch.py
│   ├── test_sketch_schema.py
│   └── test_operation_schema.py
│
├── docs/
├── output/
│
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Environment Setup

### Prerequisites

Install the following software:

- Python 3.14 or a compatible version for the application dependencies.
- FreeCAD 1.1 or a compatible version.
- Git.
- Visual Studio Code (recommended).

**Important:** The application Python environment and FreeCAD's Python runtime are separate. Do not attempt to install FreeCAD Python bindings into the main virtual environment as a substitute for the separate-process architecture.

### 1. Clone the Repository

```bash
git clone https://github.com/NARWADENIK07/agentic-ai-cad-automation.git
```

```bash
cd agentic-ai-cad-automation
```

### 2. Create a Virtual Environment

Windows:

```powershell
python -m venv .venv
```

Activate it:

```powershell
.venv\Scripts\Activate.ps1
```

Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip
```

```bash
pip install -r requirements.txt
```

Optional: project knowledge (F26) needs extra packages and a local embedding model. Without them the app runs and the knowledge routes answer a clear error:

```bash
pip install -r requirements-knowledge.txt   # chromadb, python-docx, pypdf
ollama pull nomic-embed-text                # default embedder, local only
# offline alternative, lexical only: CADSTUDIO_KNOWLEDGE_EMBEDDER=hashing
```

See `docs/rule_packs.md` for the rule pack format.

### 4. Configure FreeCAD

Install FreeCAD and make sure the FreeCAD command-line executable is available.

The application uses FreeCADCmd to execute macros independently of the main Python runtime.

The executable location may differ depending on the operating system and installation directory.

Configure the FreeCAD executable path according to the project's environment-check implementation.

### 5. Verify the Environment

```bash
python -m backend.app.main doctor
```

---

## Running the Application

The current implementation is primarily a CAD execution engine, not yet a complete interactive application.

Run the environment diagnostics:

```bash
python -m backend.app.main doctor
```

### Agent command line (F10)

Describe a part in words; the agent asks for what is missing, shows a plan, waits for your
approval, builds it on a copy, measures the result and saves a new revision:

```bash
python -m agent_core.cli --adapter freecad --workspace output/agent --project proj_demo
python -m agent_core.cli --adapter mock        # no CAD needed; results are simulated, never reported as measured
```

At `request >` type for example `Create a mounting plate 120 x 80 x 10 mm with four 8 mm holes, equally spaced from the edges.`
Answer each question (`cancel` stops). At the plan, type `approve`, `reject`, or `edit` and then `field=value; ...`
(for example `hole_edge_offset=15 mm`). Empty input or `quit` ends the session. Nothing runs before `approve`.
The language model comes from `configs/model_providers.yaml` (a local Ollama by default; set the model name there).
Revisions, STEP exports and the audit trail (`audit/events.jsonl`) are written under `--workspace`.
Only `create_mounting_plate`, `create_box` and `create_cylinder` requests can be executed so far.

Individual CAD operations can be invoked through their Python operation services.

For example, the sketch service accepts a validated `CreateSketchOperation` and executes the associated FreeCAD macro.

---

## Supported CAD Operations

### 3D Primitives

| Operation | Parameters |
|---|---|
| Box | Length, width, height |
| Cylinder | Radius, height |
| Sphere | Radius |
| Cone | Base radius, height |

### 2D Sketches

| Geometry | Parameters |
|---|---|
| Line | Start point, end point |
| Circle | Center point, radius |
| Rectangle | Origin, width, height |

### Sketch Planes

| Plane | Orientation |
|---|---|
| XY | XY plane |
| XZ | XZ plane |
| YZ | YZ plane |

---

## Testing

The project uses Pytest for unit and integration testing.

Run all tests:

```bash
python -m pytest -v
```

Run individual test modules:

```bash
python -m pytest tests/test_create_box.py -v
```

```bash
python -m pytest tests/test_create_sketch.py -v
```

```bash
python -m pytest tests/test_sketch_schema.py -v
```

### Current Test Results

**Latest verified test run: 19 passed, 0 failed.**

| Test Category | Tests Passed |
|---|---:|
| Box generation | 1 |
| Cylinder generation | 1 |
| Sphere generation | 1 |
| Cone generation | 1 |
| Sketch generation | 2 |
| Operation schema validation | 5 |
| Sketch schema validation | 7 |
| **Total** | **19** |

These results reflect the current development state and can be reproduced using the complete test command above.

---

## Development Roadmap

The project is being developed in phases.

### Phase 1 — CAD Execution Engine

- [x] Environment diagnostics
- [x] Reusable FreeCAD executor
- [x] Pydantic operation schemas
- [x] Operation validation
- [x] Box generation
- [x] Cylinder generation
- [x] Sphere generation
- [x] Cone generation
- [x] Sketch creation
- [x] Line geometry
- [x] Circle geometry
- [x] Rectangle geometry
- [x] Automated integration tests for implemented operations
- [ ] Geometric constraints
- [ ] Dimensional constraints
- [ ] Pad and Pocket operations
- [ ] Fillet and Chamfer operations
- [ ] Boolean operations
- [ ] STEP and STL export

### Phase 2 — CAD Intelligence

- [ ] Ollama integration
- [ ] Natural-language instruction processing
- [ ] CAD operation planning
- [ ] Structured operation generation
- [ ] CAD planning agent
- [ ] LangGraph workflow orchestration

### Phase 3 — Geometry Intelligence

- [ ] Advanced geometry validation
- [ ] CAD error detection
- [ ] Automatic error recovery
- [ ] Parameter modification
- [ ] Multi-step model generation

### Phase 4 — Backend Development

- [ ] FastAPI integration
- [ ] CAD generation endpoints
- [ ] Job management
- [ ] Model file management
- [ ] Execution logs and reports

### Phase 5 — Frontend Development

- [ ] React application
- [ ] Chat-based CAD interface
- [ ] Three.js 3D model viewer
- [ ] CAD model preview
- [ ] Model download functionality

### Phase 6 — Testing and Release

- [ ] End-to-end application testing
- [ ] Security validation
- [ ] Performance optimization
- [ ] Installation documentation
- [ ] Example CAD projects
- [ ] Public release

---

## Future Vision

The final objective is to develop an AI-powered engineering assistant capable of generating editable CAD models from natural-language instructions.

For example:

**User instruction:**

"Create a mounting plate with dimensions 120 mm × 80 mm × 10 mm and four mounting holes of 8 mm diameter."

**Expected workflow:**

1. Interpret the engineering instruction.
2. Identify the required sketch and dimensions.
3. Generate a structured CAD operation plan.
4. Create the base sketch.
5. Apply geometric and dimensional constraints.
6. Generate the solid using Pad.
7. Create the holes using Pocket.
8. Validate the final geometry.
9. Save the generated CAD model.

The long-term goal is to make CAD automation more accessible through intelligent, reliable, and extensible engineering workflows.

---

## License

License information will be added when the project's licensing decision is finalized.

---

## Author

**Nikhil Narwade**

- GitHub: [NARWADENIK07](https://github.com/NARWADENIK07)

---

**Note:** This project is actively under development. Features listed as planned or in progress are not yet available in the current implementation.
