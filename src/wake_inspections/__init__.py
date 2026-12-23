"""ClearPlate: the Public Health Inspection Intelligence Platform for Wake County food inspections.

The package implements docs/implementation/CONTRACTS.md. Module map:

- cli: command-line entry point (``wake-inspections``)
- workspace, catalog: workspace layout, writer lock, receipts and the DuckDB catalog
- manifest, sources, live: input manifests, the 13 acceptance checks, row parsing and live capture
- history, warehouse, release: version history, private tables and reports, release install and recovery
- disclosure, public, approvals: public bundle, disclosure rules D1-D4, publication and rollback
- backup: backup and restore with five ordered checks
- research: protocols, point-in-time features, sealed scoring, labels and evaluation
- dashboard: the Streamlit app, which reads public/ only
"""

__version__ = "0.2.0"
PRODUCT_NAME = "ClearPlate"
CODE_REVISION = f"wake-inspections-{__version__}"
