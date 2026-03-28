from app.intelligence.narrative_radar import detect_emerging_narratives
from app.intelligence.narrative_labeler import label_cluster
from app.services.logger import get_logger


logger = get_logger("radar_report")


def run_radar():

    clusters = detect_emerging_narratives()

    if not clusters:
        logger.info("No emerging narratives detected")
        return

    for i, posts in enumerate(clusters):

        label = label_cluster(posts)

        logger.info("Emerging narrative %s: %s", i, label)
        logger.info("Posts detected: %s", len(posts))
