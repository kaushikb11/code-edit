import os
import logging
from datetime import datetime


class NoHTTPRequestFilter(logging.Filter):
    def filter(self, record):
        return (
            "HTTP Request" not in record.getMessage()
        )  # Filter for OpenAI/Anthropic HTTP requests


def configure_logging(args):
    logs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(logs_dir, exist_ok=True)
    current_time = datetime.now().strftime("%Y%m%d%H%M%S")
    log_out_path = os.path.join(
        logs_dir,
        f"{args.dataset_name}_{current_time}.log".replace("/", "_"),
    )
    file_handler = logging.FileHandler(log_out_path)
    file_handler.setLevel(logging.INFO)

    # Create a stream handler
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.INFO)

    # Create a formatter
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    file_handler.setFormatter(formatter)
    file_handler.addFilter(NoHTTPRequestFilter())
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(NoHTTPRequestFilter())

    # Create a logger
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
