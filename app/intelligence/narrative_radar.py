from collections import defaultdict

from app.services.embedding_service import embed_texts
from app.storage.narrative_repository import get_activity_texts
from sklearn.metrics.pairwise import cosine_similarity


SIMILARITY_THRESHOLD = 0.82
ALERT_POST_COUNT = 5


def detect_emerging_narratives():
    texts = get_activity_texts(limit=200)

    if len(texts) < 10:
        return []

    embeddings = embed_texts(texts)

    sim_matrix = cosine_similarity(embeddings)

    groups = defaultdict(list)

    for i in range(len(sim_matrix)):
        for j in range(i + 1, len(sim_matrix)):

            if sim_matrix[i][j] > SIMILARITY_THRESHOLD:
                groups[i].append(j)

    emerging = []

    for root, members in groups.items():

        size = len(members) + 1

        if size >= ALERT_POST_COUNT:

            posts = [texts[root]] + [texts[m] for m in members]

            emerging.append(posts)

    return emerging
