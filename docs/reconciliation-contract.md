# Reconciliation contract

## First implementation profile — USD

Approved 3 December 2026. These rules apply to the ten examples unless
a fixture explicitly supplies a different run setting.

### Amount text and scale

Read the decoded CSV field exactly as supplied and retain its original text.
An accepted amount has an optional ASCII minus, one or more ASCII digits,
and an optional decimal point followed by one or two ASCII digits. Leading
zeros are allowed. Interpret accepted amounts as exact cents throughout
parsing, comparison and aggregation. No rounding occurs at any stage.

| Decoded amount field (JSON string) | Expected result |
|---|---|
| `"12"`, `"12.0"`, `"012.00"` | Each is exactly 12.00 USD. |
| `"-0.50"`, `"-0.00"` | Respectively -0.50 USD and explicit zero. |
| `""` | Missing amount. The value is unknown. |
| `"1.230"`, `"1.235"` | Excess precision. The monetary value is unresolved even when the extra digit is zero. |
| `" "`, `" 12"`, `"12 "`, `"+12"`, `".50"`, `"12."`, `"1,234.50"`, `"$12"`, `"1e2"`, `"１２"` | Invalid amount text. Retain the field for review. |

Excess precision applies when the field otherwise follows the decimal
grammar and has three or more fractional digits. All other nonempty
fields outside the accepted grammar are invalid amount text.

### Tolerance

Default to 0.00 USD. A run may explicitly supply an absolute tolerance
in nonnegative whole cents. Reject negative or fractional-cent settings.
Record the effective tolerance with the result. Example 10 supplies
0.02 USD for that fixture only.

For each comparable pair, keep the exact signed difference `d = left - right`.
Zero is equal. A nonzero difference is within tolerance when its absolute
value is at most the effective tolerance, including the boundary.
Larger differences are outside tolerance. Every signed difference keeps
its full value in the totals, including those within tolerance.

### Currency, exceptions and totals

Only the exact field `USD` is supported. A zero-length currency field
is missing. Any other nonempty field, including `usd` or a padded code,
is unsupported. Preserve both original fields. Two different nonempty
currency fields on a linked pair also produce a mismatch diagnostic.
No currency conversion is performed.

Keep both rows of a unique pair in one linked exception when either amount
or currency prevents comparison. Report each affected side, row, field and
original value. The pair difference is unavailable and other keys continue.
Keep the existing disposition of each one-sided, incomplete-key or
duplicate-key row. Diagnostics never count a source row twice.

Each row with a usable amount and exact USD currency counts once in its
own ledger total, including rows in quarantine or linked exceptions.
For a partially covered ledger, report the known USD subtotal and its
coverage (usable rows out of all rows). Its full total is unavailable.
A full ledger difference requires two complete, comparable totals.
Examples 5 and 8 govern file-level failures before final row dispositions.

### Worked profile check

Run these six unique keys together at the default tolerance. The currency
cell marked `""` is a zero-length field. These are decoded field values.

| Key | Left amount | Left currency | Right amount | Right currency | Expected pair outcome |
|---|---|---|---|---|---|
| A | `012.0` | USD | `12.00` | USD | Equal, 0.00 USD |
| B | `-0.50` | USD | `-0.51` | USD | Outside tolerance, +0.01 USD |
| C | `1.230` | USD | `1.23` | USD | Linked exception, excess precision on left |
| D | `2.00` | USD | `2.00` | EUR | Linked exception, currencies differ and right currency is unsupported |
| E | `3.00` | EUR | `3.00` | EUR | Linked exception, unsupported currency on both sides |
| F | `4.00` | `""` | `4.00` | USD | Linked exception, missing left currency |

Left known subtotal (3 of 6) is 12.00 - 0.50 + 2.00 = 13.50 USD.
Right known subtotal (4 of 6) is 12.00 - 0.51 + 1.23 + 4.00 = 16.72 USD.
Both full totals and the full ledger difference are unavailable.
The two comparable pairs and four linked exceptions cover all twelve rows.
With an explicit tolerance of 0.01 USD, B is within tolerance at the
boundary and its signed difference remains +0.01 USD. Subtotals are unchanged.

## Example 1. Unique transaction IDs in USD

Read columns by header name. Pair rows by the exact text of `txn_id`.
Every key occurs at most once per ledger. All amounts are USD with two
fractional digits. Compare the source amounts as exact decimals.
L1 and R1 denote the first data row after each ledger's header.

### Left ledger

```csv
txn_id,amount,currency
TX-101,125.40,USD
TX-102,38.70,USD
TX-103,16.05,USD
```

### Right ledger

```csv
currency,txn_id,amount
USD,TX-104,9.90
USD,TX-102,38.07
USD,TX-101,125.40
```

### Expected outcomes

| txn_id | Left row | Right row | Disposition | Contribution to left minus right (USD) |
|---|---|---|---|---:|
| TX-101 | L1 | R3 | Paired, equal amounts | 0.00 |
| TX-102 | L2 | R2 | Paired, changed amount | +0.63 |
| TX-103 | L3 | - | Quarantine, missing right counterpart | +16.05 |
| TX-104 | - | R1 | Quarantine, missing left counterpart | -9.90 |

A dash marks an absent row. A one-sided key contributes its signed amount
to the ledger difference. Only a paired key has a pairwise amount difference.
The two pairs and two one-sided keys account for all three rows on each side.

### Hand checks in USD

- The left rows give 125.40 + 38.70 = 164.10. Then 164.10 + 16.05 = 180.15.
- The right rows give 9.90 + 38.07 = 47.97. Then 47.97 + 125.40 = 173.37.
- Subtracting ledger totals gives 180.15 - 173.37 = +6.78.
- Adding the four contributions gives 0.00 + 0.63 + 16.05 - 9.90 = +6.78.

Examples 6 and 7 specify ASCII-space handling in keys. The first
implementation profile specifies the money rules beyond this fixture.

## Example 2. A duplicate composite key in USD

Use the ordered pair of exact text fields (account, ref) as the key.
A literal pipe is part of a field. Joining the fields with a pipe would
turn both distinct keys below into the same string, A|B|C.

Count key occurrences on each side before comparing amounts. If either
side repeats a key, quarantine every row bearing that key on both sides.
Record which side repeated it. Equal amounts cannot resolve the ambiguity.

### Left ledger

```csv
account,ref,amount,currency
A|B,C,12.00,USD
A,B|C,7.25,USD
A|B,C,5.00,USD
```

### Right ledger

```csv
currency,ref,account,amount
USD,B|C,A,7.25
USD,C,A|B,12.00
```

### Expected outcomes

Row references start at 1 after each header and are local to this example.

| Source rows | Disposition | Reason |
|---|---|---|
| L1, L3, R2 | Quarantine all three | Duplicate key on left (2 left, 1 right). |
| L2, R1 | Pair, equal amounts | Unique key on both sides and 7.25 USD on each. |

### Hand checks in USD

- Left rows sum to 12.00 + 7.25 + 5.00 = 24.25.
- Right rows sum to 7.25 + 12.00 = 19.25.
- Left minus right is 24.25 - 19.25 = +5.00.
- The equal pair contributes 7.25 - 7.25 = 0.00. The quarantined rows
  contribute 12.00 + 5.00 - 12.00 = +5.00 to the ledger difference.
  All three remain unresolved. One pair and three quarantined rows cover
  all five source rows exactly once.

## Example 3. An empty amount on a unique key

When a key is unique on both sides and exactly one amount field is empty,
continue reconciliation. Keep the two source rows linked in one exception,
identify the side with the missing amount, and leave the pair difference
unknown. Compare the other keys normally. Here, empty means a zero-length
CSV field under the declared amount header.

### Left ledger

```csv
txn_id,amount,currency
TX-301,,USD
TX-302,0.00,USD
TX-303,12.50,USD
```

### Right ledger

```csv
txn_id,amount,currency
TX-301,0.00,USD
TX-302,0.00,USD
TX-303,12.50,USD
```

### Expected outcomes

| Key | Left row | Right row | Disposition | Left minus right (USD) |
|---|---|---|---|---|
| TX-301 | L1 | R1 | Linked exception, missing left amount | Unknown |
| TX-302 | L2 | R2 | Equal pair, explicit zero on both sides | 0.00 |
| TX-303 | L3 | R3 | Equal pair | 0.00 |

### Hand checks in USD

- Left known subtotal (2 of 3 amounts) is 0.00 + 12.50 = 12.50.
  The full left total is unknown because L1 has no amount.
- Right total (3 of 3 amounts) is 0.00 + 0.00 + 12.50 = 12.50.
- Full left minus right is unknown. The two equal pairs contribute 0.00
  each, and the contribution from TX-301 is unknown.
- Two equal pairs and one linked exception account for all six source
  rows exactly once.

## Example 4. A missing composite-key field on both ledgers

The declared key is (account, ref). Both headers are present. Here a
missing component is a zero-length field. Check each row for a complete
key before grouping rows by key. Quarantine each incomplete row
individually and identify its missing component.

### Left ledger

```csv
account,ref,amount,currency
OPER,,7.50,USD
OPER,R-11,10.00,USD
```

### Right ledger

```csv
account,ref,amount,currency
OPER,R-11,10.00,USD
OPER,,7.50,USD
```

### Expected outcomes

| Source rows | Disposition | Contribution to left minus right (USD) |
|---|---|---:|
| L1 | Quarantine L1 individually, missing ref | +7.50 |
| L2, R1 | Equal pair on (OPER, R-11) | 0.00 |
| R2 | Quarantine R2 individually, missing ref | -7.50 |

The shared account and amount cannot establish a pair for L1 and R2.
Each contributes its known amount to its own ledger total.

### Hand checks in USD

- Left total is 7.50 + 10.00 = 17.50.
- Right total is 10.00 + 7.50 = 17.50.
- Left minus right is 17.50 - 17.50 = 0.00. The three dispositions
  give the same result, +7.50 + 0.00 - 7.50 = 0.00.
- One equal pair and two separate quarantined rows cover all four
  source rows exactly once. The two quarantined rows remain unresolved.

## Example 5. A required header is missing or duplicated

Run case A and case B separately against the same left ledger. The
required headers are txn_id, amount and currency. Each must occur
exactly once on each input before records can be reconciled.

### Left ledger for both cases

```csv
txn_id,amount,currency
TX-501,12.50,USD
```

### Case A. Right ledger with no amount header

```csv
txn_id,currency
TX-501,USD
```

Report a file-level error identifying the right input and the missing
required header amount.

### Case B. Right ledger with two amount headers

```csv
txn_id,amount,amount,currency
TX-501,12.50,21.50,USD
```

Report a file-level error identifying the right input and the duplicate
required header amount. It occurs in columns 2 and 3 (counting from 1).
Selecting the first amount would produce an unsupported match.

### Expected result in each run

Stop before matching records. Neither record receives a row-level
disposition. The valid left record's counterpart status is unknown.

The left fixture has one data record with a hand-checked total of
12.50 USD. Each right fixture visibly contains one data record.
A reader that stops at the header can leave its parsed record count
unknown. The right total and the cross-ledger difference are unavailable.

## Example 6. Preserve surrounding ASCII spaces in keys by default

Preserve leading and trailing ASCII spaces (U+0020) in each declared key
component for both duplicate detection and pairing. Keep the original
field text available for review. The JSON quotes below delimit the key
strings. In "INV-7 " the last character inside the quotes is one space.

Each source row carries 10.00 USD. Run cases A and B independently.

| Case | Left ledger (row and txn_id) | Right ledger (row and txn_id) |
|---|---|---|
| A | L1 `"INV-7"` | R1 `"INV-7 "` |
| B | L1 `"INV-7"`, L2 `"INV-7 "` | R1 `"INV-7"` |

| Case | Source rows | Disposition | Contribution to left minus right (USD) |
|---|---|---|---:|
| A | L1 | Quarantine, missing right counterpart | +10.00 |
| A | R1 | Quarantine, missing left counterpart | -10.00 |
| B | L1, R1 | Equal pair on the exact key | 0.00 |
| B | L2 | Quarantine, missing right counterpart | +10.00 |

Case A totals 10.00 USD on each side. The two one-sided contributions
sum to 0.00 USD. Both rows remain unresolved.
Case B totals 10.00 + 10.00 = 20.00 USD on the left and 10.00 USD on
the right. L2 accounts for the +10.00 USD difference. The two keys
on the left are distinct. All three source rows are accounted for.

## Example 7. An all-space key component is missing

Check each required key component before duplicate detection and pairing.
A zero-length component or one consisting entirely of one or more ASCII
spaces (U+0020) is missing. Quarantine its row individually, identify the
missing component, and retain the original field text. A nonblank key
keeps its surrounding ASCII spaces under Example 6.

Run A and B separately. Every row has account OPER. The key is (account,
ref). The table gives each ref as a JSON string and every amount in USD.
Each \u0020 escape denotes one literal ASCII space in the source value.

| Case | Left row, ref, USD | Right row, ref, USD | Expected disposition |
|---|---|---|---|
| A | L1 `"\u0020\u0020"` 10.00 | - | Quarantine L1, missing ref |
| A | - | R1 `"\u0020\u0020"` 10.00 | Quarantine R1, missing ref |
| B | L1 `"\u0020INV-7\u0020"` 4.00 | R2 `"\u0020INV-7\u0020"` 4.00 | Equal pair |
| B | L2 `"INV-7"` 6.00 | R1 `"INV-7"` 6.00 | Equal pair |

A has 10.00 USD on each side. L1 contributes +10.00 and R1 contributes
-10.00 to the ledger difference of 0.00 USD. Both remain unresolved.
B totals 4.00 + 6.00 = 10.00 USD on the left and 6.00 + 4.00 = 10.00 USD
on the right. The two equal pairs account for all four rows exactly once.

## Example 8. A UTF-8 decoding error after a valid record

Both inputs declare UTF-8. These Python byte literals specify the entire
files, including LF line endings and the final LF. The right input has
one raw FF byte in its second data line. Offsets start at zero.

| Input | Exact bytes |
|---|---|
| Left | `b'txn_id,amount,currency\nTX-801,10.00,USD\nTX-802,5.00,USD\n'` |
| Right | `b'txn_id,amount,currency\nTX-801,10.00,USD\nTX-80\xff,5.00,USD\n'` |

The right header occupies 23 bytes and the first data line occupies 17.
Five more bytes spell TX-80. The next byte, at offset 23 + 17 + 5 = 45
of the 56-byte file, is FF and cannot start a UTF-8 character.

Report a file-level decoding error identifying the right input, UTF-8,
and byte offset 45. Stop reconciliation without replacing or skipping
the byte. Neither input receives final row dispositions. In particular,
the TX-801 rows in the valid prefix cannot be published as a match.

Left totals 10.00 + 5.00 = 15.00 USD. The right total and the ledger
difference are unavailable. The valid prefix contains one complete data
record. A buffered decoder may fail before yielding it. A final parsed
row count for the right input is unknown.

## Example 9. An invalid calendar date outside the matching key

Match on the unique txn_id. The declared posted_on field must be a valid
YYYY-MM-DD calendar date. Amounts are valid USD and totals use all rows
without a date filter.

| Source rows | txn_id | Left posted_on | Left USD | Right posted_on | Right USD |
|---|---|---|---:|---|---:|
| L1, R1 | TX-901 | 2026-04-31 | 10.00 | 2026-04-30 | 10.00 |
| L2, R2 | TX-902 | 2026-05-01 | 5.00 | 2026-05-01 | 5.00 |

- TX-901 produces one linked exception covering L1 and R1. Identify L1,
  field posted_on, and preserve its original value 2026-04-31. April has
  30 days. The date comparison is unavailable. The amount comparison is
  complete and gives 10.00 - 10.00 = 0.00 USD.
- Continue with TX-902. L2 and R2 form an equal pair. Both dates are
  valid and equal, and 5.00 - 5.00 = 0.00 USD.

Left totals 10.00 + 5.00 = 15.00 USD. Right totals 10.00 + 5.00 =
15.00 USD. Left minus right is 0.00 USD, also the sum of the two pair
amount differences. The equal pair and the linked exception account for
all four source rows exactly once. TX-901 still requires date review.

## Example 10. An inclusive USD tolerance boundary

Only for this fixture, compare each uniquely keyed pair using an absolute
tolerance of 0.02 USD, inclusive. Read the two-decimal source amounts as
exact decimals. No rounding is needed. Let d be left minus right. Report
zero as equal, 0 < abs(d) <= 0.02 as within tolerance, and abs(d) > 0.02
as outside tolerance. Keep the original amounts and signed differences.

| Source rows | txn_id | Left USD | Right USD | Signed d (USD) | Outcome |
|---|---|---:|---:|---:|---|
| L1, R1 | TX-1001 | 10.00 | 9.99 | +0.01 | Within tolerance |
| L2, R2 | TX-1002 | 20.00 | 20.02 | -0.02 | Within tolerance |
| L3, R3 | TX-1003 | 30.00 | 29.97 | +0.03 | Outside tolerance |
| L4, R4 | TX-1004 | 40.00 | 40.00 | 0.00 | Equal |

Left sums to 10.00 + 20.00 + 30.00 + 40.00 = 100.00 USD. Right sums to
9.99 + 20.02 = 30.01, then 30.01 + 29.97 = 59.98, then 59.98 + 40.00
= 99.98 USD. The ledger difference is +0.02 USD. Summing the pair
differences gives +0.01 - 0.02 + 0.03 + 0.00 = +0.02 USD.

All eight rows belong to exactly one pair each. TX-1003 remains outside
tolerance even though the net difference is two cents. Swapping the
ledgers preserves all four outcomes and reverses the net to -0.02 USD.
