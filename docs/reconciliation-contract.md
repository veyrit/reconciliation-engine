# Reconciliation contract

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

General key and amount normalization, rounding, tolerance and its boundary,
and currency handling (including conversion) remain open.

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
