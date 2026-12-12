# balsa-vectorize

Tools that help an AI agent (Claude) turn scanned paper balsa model airplane plans into
vector parts ready for a laser cutter.

The agent reads the plan: which lines are part outlines, what each part is called, its
material, how many to cut. Deterministic tools do every measurement: calibration, tracing,
curve fitting, notch detection, export. Parts are stored with their meaning (material,
grain, "this notch takes the main spar"), so notches are regenerated to fit real stock
instead of traced.

Status: early setup. See [`docs/STATUS.md`](docs/STATUS.md). Why it's built this way:
[`docs/DESIGN.md`](docs/DESIGN.md).

No plans are included here. Test data is synthetic.

Passing tests don't replace a test fit: cut one part and check it against your stock
before cutting a whole sheet.

## License

MIT
