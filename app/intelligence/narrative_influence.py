import pandas as pd

from app.storage.narrative_repository import get_activity_frame


def get_influence_scores():
    df, _ = get_activity_frame()

    if df.empty:
        return None

    author_counts = (
        df.groupby("author")
        .size()
        .reset_index(name="posts")
        .sort_values("posts", ascending=False)
    )

    source_counts = (
        df.groupby("source")
        .size()
        .reset_index(name="posts")
        .sort_values("posts", ascending=False)
    )

    return author_counts.head(10), source_counts.head(10)
