import json
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.monitoring import build_monitoring_snapshot, render_prometheus_metrics, write_monitoring_snapshot


def main():
    output_path = write_monitoring_snapshot()
    snapshot = build_monitoring_snapshot()
    prometheus_path = output_path.replace(".json", ".prom")
    with open(prometheus_path, "w", encoding="utf-8") as handle:
        handle.write(render_prometheus_metrics(snapshot))

    print(
        json.dumps(
            {
                "json_output": output_path,
                "prometheus_output": prometheus_path,
                "alerts": len(snapshot["alerts"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
