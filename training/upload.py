"""Uploads training/pairs.jsonl to Adaption, so that a run can be priced. It never starts a run.

    python training/upload.py        needs the adaption package and ADAPTION_API_KEY. Uploads once, then only shows the state
"""

import json
from pathlib import Path

from adaption import Adaption

HERE = Path(__file__).parent
STATE = HERE / "dataset.json"

if __name__ == "__main__":
    client = Adaption()
    if not STATE.exists():
        made = client.datasets.upload_file(str(HERE / "pairs.jsonl"), name="atoll-unclear-pairs", processing_mode="raw",
                                           column_mapping={"prompt": "prompt", "completion": "completion"})
        STATE.write_text(json.dumps({"dataset": made.dataset_id}) + "\n")
    dataset = json.loads(STATE.read_text())["dataset"]
    client.datasets.wait_for_completion(dataset, timeout=90)
    print(client.datasets.get(dataset))
