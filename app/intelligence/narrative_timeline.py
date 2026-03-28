import pandas as pd

from app.storage.narrative_repository import get_activity_frame


def get_narrative_timeline():
    df, _ = get_activity_frame()

    if df.empty:
        return None

    df["created_at"] = pd.to_datetime(df["created_at"], format="mixed", utc=True)

    timeline = (
        df
        .set_index("created_at")[[]]
        .assign(posts=1)
        .resample("10min")
        .size()
        .reset_index(name="posts")
    )

    return timeline
