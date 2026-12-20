from dataclasses import dataclass
from typing import Optional


@dataclass
class CreatedIssue:
    external_issue_id: str
    external_issue_key: str
    external_issue_url: str
    payload: dict
    is_mock: bool = False
