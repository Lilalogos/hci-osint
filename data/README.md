# Local data (not in git)

Place runtime artifacts here after `hci_osint load` / enrichers:

| File | Purpose |
|------|---------|
| `hci.db` | SQLite graph + findings + publications |
| `geocode_cache.json` | Nominatim / city cache for the map |
| `*.log` | Serve / pipeline logs |

Generate with:

```bash
.venv/bin/python -m hci_osint load --xlsx /path/to/HCI_centers_world.xlsx
.venv/bin/python -m hci_osint run --enrichers links,openalex,...
```
