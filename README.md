# Weekly Rollup

Your robots send a summary email every day. This program reads the numbers in them, adds up the week and writes an Excel report. It also tells you when an email did not come.

![The week: a slot for every day with its emails, and the totals on the paper of an adding machine](docs/week.webp)

It runs on your own computer, reads Outlook or a folder with saved emails, and sends nothing anywhere.

## Try it without Outlook

You need Python 3.11 or newer.

```bash
pip install -r requirements.txt
python main.py --demo
```

Your browser opens a page with the invented emails of three robots. Two are already set up, the third one, Stock Check, is waiting for you.

## Use it with your emails

Open the classic Outlook app, sign in, and run:

```bash
python main.py
```

**Add a process:** choose one of its emails, then click on the numbers that you want to add up. The program finds out how to read them again tomorrow, and shows at once what the last emails would give.

![An open email with three marked numbers, next to the list of fields](docs/add.webp)

**Check a number:** click on an envelope. The numbers that were used are marked.

![An email with a table, the totals are marked](docs/email.webp)

**Save as Excel:** one sheet for every process with the days, the total and a chart, and one sheet that lists every number with the email it comes from.

No Outlook? Save the emails as `.eml` files and use `python main.py --source path/to/folder`. This also works on macOS and Linux.

## Without the page

```bash
python main.py --all --last-week
python main.py --process claim_scrub invoice_matcher --date 2026-11-10
```

```text
Claim Scrub
            Emails  Total  Success  Business Exceptions  System Exceptions
--------------------------------------------------------------------------
Mon 14 Dec       1    281      269                    4                  8
Tue 15 Dec       1    345      335                    9                  1
Wed 16 Dec       1    289      285                    2                  2
Thu 17 Dec       -      -        -                    -                  -
Fri 18 Dec       1    326      319                    6                  1
Sat 19 Dec       1    322      314                    8                  0
Sun 20 Dec       -      -        -                    -                  -
--------------------------------------------------------------------------
Total            5  1,563    1,522                   29                 12
! Thu 2026-12-17: no email

Report: C:\weekly-rollup\reports\claim_scrub_2026-12-14_to_2026-12-20.xlsx
```

| Option | What it does |
|---|---|
| `--process KEY ...` | One or more processes |
| `--all` | All processes in one file |
| `--last-week` | The week before this one |
| `--date 2026-11-10` or `--date 2026-W46` | The week with this day |
| `--start 2026-11-09 --end 2026-11-16` | Any days, `--end` is the day after the last one |
| `--output FILE` | Where to save the report, otherwise in `reports` |
| `--source FOLDER` | Saved `.eml` files instead of Outlook |
| `--config FILE` | Another configuration |

**Every Monday by itself:** in the Windows Task Scheduler, create a task that starts `python` with the arguments `C:\weekly-rollup\main.py --all --last-week`. Choose "Run only when user is logged on", because Outlook has to be open.

## Numbers you can trust

- A number that is not in the email is shown as missing, and never as 0.
- A day without an email is marked. You can say on which days an email is normal.
- Dates, times and codes like `Q4` are not mistaken for numbers, and "Subtotal" is not "Total".
- Tables inside of tables, which many emails use for their layout, are not counted twice.
- If the same summary comes twice a day, you choose: add both, or only use the last one.

## The configuration

The page writes [config/processes.json](config/processes.json). You can also edit it yourself, all options are explained in [docs/configuration.md](docs/configuration.md).

## How it is built

```text
main.py              Starts the program
rollup/
  cli.py             Command line
  server.py          The page, only for this computer
  web/               HTML, CSS and JavaScript of the page
  sources.py         Outlook, or a folder with saved emails
  content.py         Turns an email into tables and lines of text
  extract.py         Finds the numbers in them
  numbers.py         What counts as a number
  collect.py         Adds up days and weeks
  excel.py           Writes the report
  demo.py            Invented emails
tests/               Emails in all shapes, the report, an imitation of Outlook
```

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
```

Every pull request runs these checks on Windows and Linux.

The font [B612](https://github.com/polarsys/b612) is included under the [SIL Open Font License](rollup/web/fonts/LICENSE.txt).
