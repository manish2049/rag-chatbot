import atexit
import os
import shutil
import tempfile

# Tests never touch real data.
if "NOTEWISE_DATA_DIR" not in os.environ:
    os.environ["NOTEWISE_DATA_DIR"] = tempfile.mkdtemp(prefix="notewise-test-")
    atexit.register(shutil.rmtree, os.environ["NOTEWISE_DATA_DIR"], True)


async def settled(client, timeout: float = 60) -> list[dict]:
    """Wait until no uploaded document is still being read in the background; return all documents."""
    import asyncio
    for _ in range(int(timeout / 0.05)):
        documents = (await client.get("/api/documents")).raise_for_status().json()["documents"]
        if all(d["status"] != "processing" for d in documents):
            return documents
        await asyncio.sleep(0.05)
    raise AssertionError("documents were still processing")
