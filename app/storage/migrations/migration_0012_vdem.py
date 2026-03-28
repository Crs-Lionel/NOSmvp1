"""Migration 0012 — V-Dem (Varieties of Democracy) country scores table.

Stores annual democracy indicators per country from the V-Dem dataset.
Used by the narrative enrichment layer to attach quantitative political
context to detected narratives (e.g. press freedom score for the country
a narrative originates from).

Key indicators stored:
  v2x_polyarchy       — Electoral democracy index        (0-1)
  v2x_libdem          — Liberal democracy index          (0-1)
  v2x_freexp_altinf   — Freedom of expression index      (0-1)
  v2x_civil_liberties — Civil liberties index            (0-1)
  v2mecenefi          — Internet censorship effort       (-3 to 3, higher = more censorship)
  v2mefreedom         — Press/media freedom              (-3 to 3, higher = more freedom)
  v2elintmon          — Electoral integrity monitoring   (-3 to 3)
  v2elfrfair          — Free and fair elections          (-3 to 3)
  regime_type         — Closed autocracy / Electoral autocracy / Electoral democracy / Liberal democracy
"""


def apply(cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS vdem_country_scores (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            country_name        TEXT    NOT NULL,
            country_text_id     TEXT    NOT NULL,
            year                INTEGER NOT NULL,
            v2x_polyarchy       REAL,
            v2x_libdem          REAL,
            v2x_freexp_altinf   REAL,
            v2x_civil_liberties REAL,
            v2mecenefi          REAL,
            v2mefreedom         REAL,
            v2elintmon          REAL,
            v2elfrfair          REAL,
            regime_type         TEXT,
            updated_at          TEXT    NOT NULL,
            UNIQUE (country_text_id, year)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vdem_country ON vdem_country_scores (country_text_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vdem_year ON vdem_country_scores (year)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vdem_name ON vdem_country_scores (country_name)"
    )
