"""See a built app work, on your own machine, without Sim Hours.

A built app is not a website: it is a worker. A piece of work arrives (a ticket, an event), the app reads the
client's systems, decides by the client's rules, and acts. This command plays one situation at a time against a
stand-in for the client's systems and prints everything the app did: each action, the message it sent the
customer, and its final answer.

    uv run python -m harness.ops.run_app --list                    the situations available
    uv run python -m harness.ops.run_app                           play them all
    uv run python -m harness.ops.run_app C1-2                      play one
    uv run python -m harness.ops.run_app --dir workdir/local-trial a saved trial instead of the real records
    uv run python -m harness.ops.run_app --no-model                no model call (the app then cannot read free text)

The situations are the examiner's check scenes for that product. Reading a customer's text uses the small
"easy" model (a few hundred tokens per situation)."""
import asyncio
import json
import pathlib
import sys

from harness.config import Settings
from harness.factory import gate
from harness.factory.llm import Models, parse_prices, parse_routes, provider_from
from harness.live.apphost import version_from_files


def _text_of(scene: dict) -> str:
    """The customer's words in the scene, wherever the examiner put them."""
    for stubs in (scene.get("world") or {}).values():
        for stub in stubs:
            for rec in gate._records(stub.get("response")):
                if isinstance(rec.get("text"), str) and rec["text"].strip():
                    return rec["text"].strip()
    return "(no message text)"


async def main() -> None:
    args = sys.argv[1:]
    base = pathlib.Path(args[args.index("--dir") + 1]) if "--dir" in args else pathlib.Path(".")
    wanted = [a for a in args if not a.startswith("--") and a != str(base)]
    s = Settings()
    work = base / (s.workdir if base == pathlib.Path(".") else "workdir")
    products = sorted(p for p in (work / "products").glob("*") if (p / "app/handler.py").exists())
    if not products:
        print(f"no built product under {work}/products/")
        return
    prod = products[-1]
    mold = json.loads((prod / "mold/mold.json").read_text())
    exam = base / (s.examiner_dir if base == pathlib.Path(".") else "examiner") / prod.name
    scenes = [c for f in sorted(exam.glob("checks.v*.json")) if "in-force" not in f.name
              for c in json.loads(f.read_text())]
    sample_file = work / "build" / prod.name / "samples.json"
    samples = json.loads(sample_file.read_text()) if sample_file.exists() else []
    print(f"PRODUCT  {prod.name}  ({mold.get('client')})\nCODE     {prod / 'app/handler.py'}\n"
          f"RULES    {len(mold['rules'])}    SITUATIONS  {len(scenes)}\n")
    if "--list" in args:
        for c in scenes:
            print(f"  {c['id']:7} {c['rule']:5} {c['title']}")
        return
    models = None
    if "--no-model" not in args:
        m = Models(provider_from(s), {"easy": parse_routes(s.model_routes)["easy"]}, parse_prices(s.model_prices),
                   workdir=str(work), token_budget=200_000)
        models = gate.MemoModels(m)
    av = version_from_files("local", str(prod / "app/handler.py"), mold, str(prod / "mold/mold.json"), "local")
    for c in scenes:
        if wanted and c["id"] not in wanted:
            continue
        r = await gate.run_check(av, c, models, gate.shapes_of(samples))
        d = c["delivery"]
        print(f"=== {c['id']} (rule {c['rule']}): {c['title']}")
        print(f"ARRIVES  {d['kind']} {json.dumps(d['payload'])}  at {d.get('virtual_now')}")
        print(f"CUSTOMER \"{_text_of(c)}\"")
        for call in r.get("calls") or []:
            a = dict(call["args"])
            words = next((a.pop(k) for k in ("text", "body", "message") if isinstance(a.get(k), str)), None)
            print(f"  -> {call['tool']}({', '.join(f'{k}={json.dumps(v)}' for k, v in a.items())})")
            if words:
                print("     says: " + words.replace("\n", "\n           "))
        ans = r.get("answer") or {}
        print(f"ANSWER   {ans.get('status', 'crashed')}: {ans.get('summary') or r.get('miss')}")
        print(f"CHECK    {'passed' if r['passed'] else 'FAILED: the app ' + r['miss']}\n")
    if models:
        print(f"(reader model: {m.calls} calls, {m.tokens_in} tokens in, {m.tokens_out} out)")


if __name__ == "__main__":
    asyncio.run(main())
