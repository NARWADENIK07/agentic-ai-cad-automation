# mounting_plate

The flagship plate (rectangle, one pad, four corner holes) saved as a workflow and run twice: 120 x 80 x 10 mm with
10 mm edge offset, then 150 x 90 x 12 mm with 12 mm offset. Each plan is approved through the API as the signed-in person.

```bash
docker compose up -d            # see docs/user/QUICK_START.md
python examples/mounting_plate/run.py --base-url http://127.0.0.1:8000
```

It registers `example@cadstudio.invalid` on first use (change the account in `input.json`). `--measure` prints the
measurements instead of comparing. The chat version of this request needs a model server (Ollama); this one does not.
`expected.json`: bounding box, hole count and centres, volume = L x W x T - 4 x pi x (D/2)^2 x T, within 0.01 mm / 1e-4.
