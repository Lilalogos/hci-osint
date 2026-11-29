"""Entity types mirroring Flowsint entity model."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class NodeType(str, Enum):
    LAB = "Lab"
    ORGANIZATION = "Organization"
    INDIVIDUAL = "Individual"
    WEBSITE = "Website"
    DOMAIN = "Domain"
    LOCATION = "Location"
    DOCUMENT = "Document"
    EMAIL = "Email"
    PHONE = "Phone"
    SOCIAL = "SocialAccount"
    USERNAME = "Username"


class EdgeType(str, Enum):
    PART_OF = "PART_OF"
    LEADS = "LEADS"
    HAS_WEBSITE = "HAS_WEBSITE"
    ON_DOMAIN = "ON_DOMAIN"
    LOCATED_IN = "LOCATED_IN"
    COAUTHOR = "COAUTHOR"
    POSSIBLE_DUPLICATE = "POSSIBLE_DUPLICATE"
    AUTHORED = "AUTHORED"
    IN_CITY = "IN_CITY"
    IN_COUNTRY = "IN_COUNTRY"
    HAS_EMAIL = "HAS_EMAIL"
    HAS_PHONE = "HAS_PHONE"
    HAS_SOCIAL = "HAS_SOCIAL"
    HAS_USERNAME = "HAS_USERNAME"
    BREACHED = "BREACHED"
    SAME_TOPIC = "SAME_TOPIC"


class SiteStatus(str, Enum):
    ALIVE = "жив"
    REDIRECT = "редирект"
    DOMAIN_CHANGE = "смена домена"
    DEAD = "мёртв"
    ERROR = "ошибка"
    UNKNOWN = "не проверен"


class PubType(str, Enum):
    ARTICLE = "статья"
    PREPRINT = "препринт"
    NEWS = "новость"


class Node(BaseModel):
    id: str
    type: NodeType
    label: str
    data: dict[str, Any] = Field(default_factory=dict)


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: EdgeType
    label: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class Finding(BaseModel):
    """Result produced by an enricher, attached to a node."""

    node_id: str
    enricher: str
    kind: str
    value: str
    confidence: float = 1.0
    source: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Publication(BaseModel):
    id: str
    title: str
    authors: str = ""
    venue: str = ""
    pub_type: PubType = PubType.ARTICLE
    published: Optional[date] = None
    doi: Optional[str] = None
    arxiv_id: Optional[str] = None
    url: Optional[str] = None
    sources: list[str] = Field(default_factory=list)
    lab_ids: list[str] = Field(default_factory=list)
    country: str = ""
    confidence: float = 1.0
    is_new: bool = False
    data: dict[str, Any] = Field(default_factory=dict)


class LabRecord(BaseModel):
    """Raw row from the Excel sheet."""

    row_num: int
    name: str
    organization: str
    country: str
    city: str
    level: str
    leaders_raw: Optional[str] = None
    topic: str = ""
    website: Optional[str] = None
    sigchi: Optional[str] = None
    link_check: Optional[str] = None
