"""Enricher registry — import modules to register them."""

from hci_osint.enrichers.base import ENRICHERS, get_enricher, list_enrichers  # noqa: F401

# Side-effect imports to populate registry
from hci_osint.enrichers import (  # noqa: F401
    website_status,
    openalex_leaders,
    coauthors,
    duplicates,
    pub_openalex,
    pub_dblp,
    pub_arxiv,
    pub_site_feeds,
    pub_site_crawler,
    osint_contacts,
    osint_socials,
    osint_gravatar,
    osint_whois,
    osint_hudsonrock,
    osint_breaches,
    topics,
)
