# anyquotes

Picks a random quote from `.csv` quote files and renders it through a configurable template. Every quote is equally likely, whichever file holds it (a big file isn't under-represented next to a small one).

- **Launcher**: `main_anyquotes.py`
- **Default port**: `8001`
- **Data**: `data/anyquotes/*.csv` — UTF-8, `;`-separated, one quote per line, first line is the header. Despite the extension these aren't CSV-quoted: `;` is a plain separator and a `"` inside a field is a literal quotation mark, kept as is (so a quote can't contain `;`). The header must have `QUOTE` and `AUTHOR` columns (any casing, any order); other columns are ignored (e.g. `FamousQuotes.csv`'s `GENRE` column), see `anyquotes.Quote`. Every `*.csv` file under the module's data folder is indexed at startup; add a new file to add a new source, no code changes needed. A file with no data row is skipped with a warning; a row missing its quote or author renders a placeholder quote.
- **Config** (`modulesKIT/config.json`, under `modules.anyquotes.data`):
  - `template` — the quote's render template. `<quote>`, `<author>`, and `<source_file>` (the file name without `.csv`) are substituted in. Optional: without it, the template is `<quote>`, a new line, then `> <author>`.

## Routes / Discord commands

| Discord command | Route | Params |
|---|---|---|
| `!quote` | `GET /api/anyquotes/quote` | none |

## Example

```bash
curl "http://127.0.0.1:8001/api/anyquotes/quote"
```

## See also

- [`../HOWTO.md`](../HOWTO.md) — `anyquotes` is the reference implementation walked through there for building a new module.
