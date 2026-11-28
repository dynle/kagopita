# CSV storage scope

- Own catalog, import and account storage. Private runtime files live under `KAGOPITA_DATA_DIR` (default `database/data`). Use temporary directories in tests.
- Preserve uppercase CSV schemas and JAN leading zeros. Keep legacy product CSV reads, header migration backups, existing IDs and photos compatible. Reuse atomic writes and store locks.
- Prices are integer, tax-inclusive JPY. Tax category is metadata. Preserve the stored password hashes and keep credentials out of exports and logs.
- Inspect consumers in `web/` or `jev/` only if the storage contract changes. Test affected catalog/import or auth paths with pytest.
