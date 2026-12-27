# F57 spike (2026-12-25)

Question: can the existing FreeCAD handlers draw an approved plan in an **open** window, with the approval gate, validation and revisions unchanged? **Answer: yes**, on the setup below.

| Setup | |
|---|---|
| Code | tag `F33-done` (`e56af7b`) |
| FreeCAD | 1.1.3, conda-forge build, Python 3.14, Linux, virtual display (Xvfb, software OpenGL) |
| Model answers | scripted (`FakeProvider`), **no real language model** |

| Checked | Result |
|---|---|
| Steps sent to FreeCAD before approval | none |
| Plate 120 x 80 x 10 mm, four 8 mm holes: sketch, pad, holes | completed; adapter inspection 6 of 6, plan expectations 10 of 10; revision 1 saved |
| Box 100 x 60 x 30 mm **with the stage C change**: sketch, pad | completed; 4 of 4 and 4 of 4; revision 1 saved |
| Copy of the plate opened in a new headless process | 120 x 80 x 10 mm, one valid solid, volume 93989.38 mm3 (the calculated value), 4 holes |
| Editing `plate_length` to 150 mm in that copy | the solid became 150 mm long |
| Undo three times, redo three times | empty document, then the same volume |
| Pad on a sketch that does not exist; holes outside the plate | refused; document unchanged after `abortTransaction` |
| Wrong token; operation `exec` | `AUTHENTICATION_REQUIRED`; `UNKNOWN_OPERATION` |

**Not checked:** Snap FreeCAD 1.1.4, a real display, Windows, a real model, user edits during a run, lost answers, cancel.

FreeCAD 1.1.3 prints that `Midplane` is deprecated in favour of `SideType` (`_extrude`, `_op_add_hole`). It works today; log it for F37.

## Run it

```bash
export LIVE_SESSION_FILE=/tmp/live_session.json
export LIVE_RUNTIME=$PWD/cad_engine/runtime/freecad_runtime.py
freecad docs/plan/spikes/F57/live_addon.py &        # wait for the session file
export FREECAD_CMD=/path/to/freecadcmd
python docs/plan/spikes/F57/live_demo.py plate      # `box` draws a sketch only after stage C
```

A Snap FreeCAD cannot read `/tmp` or hidden folders of the host: put the session file in a normal folder of your home. The demo closes FreeCAD at the end.
