import importlib

from app.services.logger import get_logger


logger = get_logger("collector_loader")

def load_collector(name):

    try:

        module = importlib.import_module(f"app.collectors.{name}_collector")

        func_name = f"fetch_{name}"

        if hasattr(module, func_name):

            return getattr(module, func_name)

        else:

            logger.error("Collector function %s not found", func_name)

            return None

    except Exception as e:

        logger.exception("Failed loading collector: %s", name)

        return None
