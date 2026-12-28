from pathlib import Path
import json

REPO_ROOT = Path(__file__).resolve().parents[2]


def load(split):
    from datasets import load_dataset

    return [
        (row["question"], row["answer"])
        for row in load_dataset("zai-org/DeepDive", split=split)
    ]


if __name__ == "__main__":
    output = REPO_ROOT / "artifacts/deepdive/tasks.jsonl"
    split = "qa_sft"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w") as output:
        for index, (question, answer) in enumerate(load(split=split), 1):
            output.write(
                json.dumps(
                    {
                        "task_id": f"deepdive-{split}-{index:04d}",
                        "question": question,
                        "answer": answer,
                    }
                )
                + "\n"
            )
