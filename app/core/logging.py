import logging


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # NeMo and Lightning are very chatty at INFO.
    for noisy in ("nemo_logger", "lightning", "pytorch_lightning", "numba"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
