from dataclasses import dataclass
from datetime import datetime

@dataclass
class Event:

    source: str
    platform: str
    content: str
    author: str
    url: str
    timestamp: datetime

    language: str = "unknown"