"""Migration 0013 — V-Party (Varieties of Party Identity and Organization) table.

Stores party-level political indicators from the V-Party dataset.
Complements the V-Dem country scores (migration_0012) by providing
party-specific context: populism, anti-pluralism, ideology positioning.

Coverage: 1,955 parties × 169 countries × 1970-2019
Variables: 384 (we store the narrative-intelligence-relevant subset)

Key indicators:
  ep_v8_popul_rhetoric  — Populism score       (0-1, higher = more populist)
  ep_antiplural_score   — Anti-pluralism index  (0-1, higher = more anti-pluralist)
  ep_people_vs_elite    — Anti-elite salience   (0-10, higher = stronger anti-elite rhetoric)
  v2pariglef            — Party position on economic left-right axis
  v2pawomcand           — Share of women candidates
  v2paseatshare         — Seat share in lower chamber (%)
  v2pavote              — Vote share in lower chamber (%)

Research finding: Anti-pluralism (not populism alone) is the strongest
predictor of would-be autocratizers (V-Dem Working Paper 116).
"""


def apply(cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS vparty_scores (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            country_name         TEXT    NOT NULL,
            country_text_id      TEXT    NOT NULL,
            year                 INTEGER NOT NULL,
            party_name           TEXT    NOT NULL,
            party_short          TEXT,
            party_id             TEXT,
            ep_v8_popul_rhetoric REAL,
            ep_antiplural_score  REAL,
            ep_people_vs_elite   REAL,
            v2pariglef           REAL,
            v2paseatshare        REAL,
            v2pavote             REAL,
            v2pawomcand          REAL,
            v2paplur             REAL,
            updated_at           TEXT    NOT NULL,
            UNIQUE (party_id, year)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vparty_country ON vparty_scores (country_text_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vparty_year ON vparty_scores (year)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vparty_name ON vparty_scores (party_name)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vparty_populism ON vparty_scores (ep_v8_popul_rhetoric)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_vparty_antiplural ON vparty_scores (ep_antiplural_score)"
    )
