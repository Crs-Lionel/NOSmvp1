"""Narrative Intelligence Ontology — persistent, typed, relationship-aware object graph.

Object types:
  Actor       — named entities (persons, orgs, accounts, state actors)
  Narrative   — resolved narrative clusters with cross-run identity
  Relationship — typed edges between any two objects

Relationship types:
  AMPLIFIES    — Actor promotes/spreads a Narrative
  ORIGINATES   — Actor is primary source of a Narrative
  CO_OCCURS    — Two Actors consistently appear together
  BELONGS_TO   — Narrative is part of a Campaign
  TARGETS      — Narrative targets an Actor or group
  COORDINATES  — Two Actors show coordinated behavior (CIB signal)
"""
