import argparse
import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Dict, List

import pandas as pd
from datasets import Dataset, load_dataset
from tqdm import tqdm

from .config import configure_logging
from .editor import Editor
from .metrics import ast_match, format_code, string_match

logger = logging.getLogger(__name__)


def process_case(case: Dict[str, Any], editor: Editor) -> Dict[str, Any]:
    """Process a single case using the editor."""
    try:
        raw_output, suggested_edits, final_code = editor.run(
            case["file_before"], case["instructions"]
        )
        case.update(
            {
                "final_code": final_code or "",
                "suggested_edits": suggested_edits or "",
                "raw_output": raw_output or "",
            }
        )
    except Exception:
        logger.exception("Failed to create a valid update")
        case.update(
            {"final_code": "N/A", "suggested_edits": "N/A", "raw_output": "N/A"}
        )

    case["final_code"] = format_code(case["final_code"])
    case["file_after"] = format_code(case["file_after"])
    case["ast_match"] = ast_match(case["final_code"], case["file_after"])
    case["string_match"] = string_match(case["final_code"], case["file_after"])
    return case


def process_dataset(
    dataset: Dataset, num_instances: int, num_workers: int, editor: Editor
) -> List[Dict[str, Any]]:
    """Process the dataset using multiple workers."""
    selected_num_instances = min(num_instances, len(dataset))
    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = [
            executor.submit(process_case, dataset[i], editor)
            for i in range(selected_num_instances)
        ]
        results = []
        for future in tqdm(
            as_completed(futures), total=len(futures), desc="Processing cases"
        ):
            results.append(future.result())

    return results


def save_results(results: List[Dict[str, Any]], dataset_name: str) -> None:
    """Save the results to a JSON file."""
    df = pd.DataFrame(results)
    logger.info(f"AST match mean: {df['ast_match'].mean():.4f}")
    logger.info(f"String match mean: {df['string_match'].mean():.4f}")
    output_dir = os.path.join(os.path.dirname(__file__), "results")
    os.makedirs(output_dir, exist_ok=True)
    current_time = datetime.now().strftime("%Y%m%d%H%M%S")
    output_path = os.path.join(
        output_dir, f"{dataset_name}_{current_time}.json".replace("/", "_")
    )
    df.to_json(output_path)
    logger.info(f"Results saved to {output_path}")


def main() -> None:
    """Main function to orchestrate the dataset processing."""
    parser = argparse.ArgumentParser(
        description="Process dataset with AI-powered code editor."
    )
    parser.add_argument(
        "--dataset_name", type=str, required=True, help="Name of the dataset to load."
    )
    parser.add_argument(
        "--num_instances", type=int, default=200, help="Number of instances to process."
    )
    parser.add_argument(
        "--num_workers", type=int, default=20, help="Number of worker threads."
    )
    args = parser.parse_args()
    configure_logging(args)

    logger.info(f"Selected dataset: {args.dataset_name}")

    dataset = load_dataset(args.dataset_name)["train"]  # type: ignore
    assert isinstance(dataset, Dataset)

    editor = Editor()

    results = process_dataset(dataset, args.num_instances, args.num_workers, editor)
    logger.info(
        f"Total tokens used: completion:{editor.total_completion_tokens_used} input:{editor.total_input_tokens_used}"
    )
    save_results(results, args.dataset_name)


if __name__ == "__main__":
    main()
