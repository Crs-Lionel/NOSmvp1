import pandas as pd

from app.storage.narrative_repository import get_activity_frame


TIME_WINDOW = 120
MIN_ACCOUNTS = 4


def detect_coordination():
    df, _ = get_activity_frame()

    if df.empty:
        return None

    df["created_at"] = pd.to_datetime(df["created_at"], format="mixed", utc=True)
    df = df.sort_values("created_at")

    suspicious = []

    for i in range(len(df)):
        base_time = df.iloc[i]["created_at"]
        window = df[
            (df["created_at"] >= base_time) &
            (df["created_at"] <= base_time + pd.Timedelta(seconds=TIME_WINDOW))
        ].copy()

        authors = window["author"].dropna().unique()
        sources = window["source"].dropna().unique()

        window["keywords"] = (
            window["content"]
            .fillna("")
            .str.lower()
            .str.extract(r"(india|modi|kashmir|economy|china|pakistan)")
        )

        keyword_counts = window["keywords"].value_counts()

        if len(authors) >= MIN_ACCOUNTS and not keyword_counts.empty:
            suspicious.append({
                "start_time": base_time,
                "accounts": len(authors),
                "sources": len(sources),
                "posts": len(window),
                "top_keyword": keyword_counts.index[0]
            })

    return suspicious
