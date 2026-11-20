# Configuration

`config/processes.json` has one entry for every process. The page writes this file, but you can edit it too. The program checks it at every start and says what is wrong.

```json
{
  "processes": {
    "claim_scrub": {
      "display_name": "Claim Scrub",
      "folder": "Inbox",
      "subject_contains": "Claim Scrub finished",
      "days": ["mon", "tue", "wed", "thu", "fri"],
      "repeat": "sum",
      "fields": [
        { "name": "Total", "label": "Total claims" },
        { "name": "Failed", "mode": "table_column", "column_header": "Failed", "aggregate": "total_row" }
      ]
    }
  }
}
```

The key, here `claim_scrub`, is the name for the command line.

## Which emails

At least one of the first three is needed. If there are several, all of them have to fit. Upper and lower case do not matter.

| Option | Meaning |
|---|---|
| `subject_contains` | Words in the subject |
| `match_text` | Words in the text of the email |
| `sender_contains` | A part of the name or the address of the sender |
| `folder` | `Inbox`, a folder like `Inbox/Reports`, or a shared mailbox like `team@example.com/Inbox` |
| `days` | Days on which an email is expected, Monday to Friday if it is not set. Other days are never "missing" |
| `repeat` | Several emails on one day: `sum` adds them up, `last` only uses the last one |

## Which numbers

### A number with a label

For `Total: 42`, `Total - 42`, a table with the label on the left, or a label with the number below it.

| Option | Meaning |
|---|---|
| `name` | The name in the report |
| `label` | The words next to the number. The plural also fits |
| `occurrence` | If the label comes more than once: `first`, `last` or `sum` |

### A column of a table

For a table with one row per item, like one row per clinic.

| Option | Meaning |
|---|---|
| `name` | The name in the report |
| `mode` | `table_column` |
| `column_header` | The title of the column |
| `aggregate` | `total_row` uses the row with the total, `sum_rows` adds up all other rows |
| `total_row_keyword` | The word at the start of the row with the total, `total` if it is not set |

## What does not work

Numbers in pictures or charts, and numbers in sentences without a fixed word before them, like "we had around 40 cases today".
