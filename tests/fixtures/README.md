# Test fixtures

Small files in the layouts of the real Stats SA exports. Every number and every ward list here is
invented. Real data files are never copied into the repo.

- `superweb/ward_by_sex.csv`: plain 8-digit labels, a column header, and a `Total` column.
- `superweb/persons_2016.csv`: `19100001 : Ward 1` labels and a single value column with no
  column header line.
- `superweb/persons_1996_2011.csv`: `10101001: Ward 1` labels and a `Total` column that sums
  the census years.

The full fake raw folder (all six exports, the spreadsheet zip and a manifest) is built at test
time by `tests/ingest/conftest.py`, so its SHA-256 values never depend on line endings.
