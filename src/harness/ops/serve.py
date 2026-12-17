"""The container's entrypoint: serve the front door on $PORT.

In the Sim Hours sandbox (SIMHOURS_WORKDIR is set) every working file lives in that folder: product repositories,
releases, the ledger, conversations, molds, the examiner's records and the SQLite database. Changing into it
first makes every relative path in the harness land there."""
import logging
import os
import pathlib

import uvicorn


def main() -> None:
    work = os.environ.get("SIMHOURS_WORKDIR")
    if work:
        pathlib.Path(work).mkdir(parents=True, exist_ok=True)
        os.chdir(work)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)   # request lines carry addresses we do not want in logs
    uvicorn.run("harness.main:app", host="0.0.0.0", port=int(os.environ.get("PORT") or 8000), log_level="info")


if __name__ == "__main__":
    main()
