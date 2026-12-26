# CSV Roundtrip Guard

**Did Excel, Sheets or your CRM quietly change your data? Compare the export with the original and find out.**

A portable Claude Code skill with a dependency-free Python audit tool. Matches records by a stable key, compares exact cell strings, and reports missing rows, changed columns, lost leading zeros, changed numeric text, Unicode differences and altered dates. Reordered rows do not create false differences.

This is an independent open-source tool, not an official Anthropic product. It does not claim to be the first CSV auditing skill.

## Install in Claude Code

Requires Git and Python 3.10+. Run from the directory in which you want to keep the clone:

```sh
git clone https://github.com/ismailysmz/csv-roundtrip-guard.git
mkdir -p ~/.claude/skills
cp -R csv-roundtrip-guard/skills/csv-roundtrip-guard ~/.claude/skills/
```

If a skill with that name is already installed, review it before copying over it. Start a new Claude Code session, then ask:

```text
/csv-roundtrip-guard Compare original.csv and returned.csv using record_id as the key.
```

Or describe the problem naturally: “Check whether Excel changed customer codes or amounts in this re-export.” The skill uses the standard `SKILL.md` format; other compatible agents can use the same folder. No MCP server or network service is required.

## Try the standalone tool

From the repository root:

```sh
python3 skills/csv-roundtrip-guard/scripts/audit.py \
  examples/before.csv examples/after.csv --key record_id
```

The synthetic demo contains two matched rows, one missing row, one added row and eight changed cells, including two lost-zero values. The command returns **1** because differences are found; that is expected.

For Turkish Excel exports and a composite key:

```sh
python3 skills/csv-roundtrip-guard/scripts/audit.py original.csv returned.csv \
  --key order_id --key line_id \
  --before-delimiter ';' --after-delimiter ';' \
  --before-encoding cp1254 --after-encoding utf-8-sig \
  --report audit.json
```

Choose encodings and delimiters from your actual exports; the example is not a locale detection rule. Defaults: comma separator and UTF-8 with optional BOM. Use `--after-delimiter tab` for TSV. `--help` lists all options.

| Exit status | Meaning |
| --- | --- |
| `0` | Parsed cell strings, column names and key sets are equal |
| `1` | Differences found; review the JSON report |
| `2` | Audit incomplete or invalid input; do not treat as a pass |

## What the result means

- Compares decoded text exactly. Does not convert currencies, infer date order or round numbers.
- Ignores row/column order, file BOM, record line endings and CSV quoting. Embedded whitespace/newlines and Unicode normalization remain significant.
- Reports complete difference counts and up to 20 cell examples by default. `--max-examples` adjusts the example cap.
- Requires an unchanged unique key, optionally composite. Blank/duplicate keys, missing key columns, duplicate/empty headers, ragged rows and decoding errors stop the audit.
- A changed key counts as a removed record plus an added record. There is no fuzzy identity matching.
- Runs locally, reads inputs, writes only a new report when requested, and refuses to overwrite existing paths.
- Omits raw key/cell values by default. Reports still include column names, record positions and counts; they are **not anonymized**. `--show-values` explicitly includes raw values in examples.

Diagnostic categories are hints. `numeric_text_changed` does not prove precision loss, and `date_text_changed` does not prove a day/month reversal. A format change can be intentional. CSV cannot distinguish a null from an empty string or establish spreadsheet cell types, formulas versus literal text, or business equivalence.

The tool holds both inputs in memory and checks at most 200,000 data records per file by default. Beyond `--max-rows` it fails rather than returning a sampled pass. Raise the limit only when memory permits. Standard CSV quoting with double quotes is supported; unusual escape/quote dialects require conversion to a supported dialect before auditing. Python's default CSV field-size limit applies.

## Türkçe

Excel veya başka bir uygulamadan geri alınan CSV'de baştaki sıfırlar, büyük sayılar, Türkçe karakterler ya da tarihler değişti mi? Bu skill, iki dosyayı sabit bir kayıt kimliğiyle eşleştirip değişiklikleri raporlar. Dosyaları değiştirmez; eksik basamakları tahmin ederek geri üretmez. Varsayılan rapor hücre değerlerini göstermez. Kullanım örneği: `/csv-roundtrip-guard once.csv ve sonra.csv dosyalarını record_id ile karşılaştır`.

## Development

```sh
python3 -m unittest discover -s tests -v
```

Tests cover reordering, composite keys, zero loss, long-number changes, Turkish encoding, Unicode normalization, row/schema changes, malformed inputs, bounded examples, privacy defaults and overwrite protection. CI runs on Python 3.10 and 3.13.

When contributing a reproduction, use synthetic records instead of real customer exports. Improvements should preserve exact comparison, explicit parsing choices and failure on incomplete audits.

## References and license

- [Claude Code skills documentation](https://code.claude.com/docs/en/skills)
- [Python CSV documentation](https://docs.python.org/3/library/csv.html)
- [MIT license](LICENSE)
