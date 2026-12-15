# Expected answers

The correct figures for each prompt in [test_prompts.md](test_prompts.md). `scripts/expected_answers.py` writes this file from the analysis engine. Do not edit it by hand.

Slips are in calendar days.

## P1. Revisions

| Revision | Data date | Activities |
| --- | --- | --- |
| R01 | 2026-09-01 | 291 |
| R02 | 2026-11-02 | 291 |

## P2. Facade slips

- 33 of 33 facade activities slipped.
- The slips are 7 to 21 days.
- Status in R02: 33 of them are already completed.

| Activity | Name | R01 finish | R02 finish | Slip (days) | Float (days) | Critical |
| --- | --- | --- | --- | --- | --- | --- |
| A0061 | Curtain wall install - L00 North | 2026-06-18 | 2026-07-09 | 21 | -5 | yes |
| A0062 | Curtain wall install - L00 South | 2026-06-16 | 2026-06-23 | 7 | 5 | no |
| A0063 | Curtain wall install - L00 Core | 2026-06-23 | 2026-07-14 | 21 | 5 | no |
| A0064 | Curtain wall install - L01 North | 2026-06-23 | 2026-07-05 | 12 | 5 | no |
| A0065 | Curtain wall install - L01 South | 2026-06-25 | 2026-07-02 | 7 | 5 | no |
| A0066 | Curtain wall install - L01 Core | 2026-06-24 | 2026-07-11 | 17 | 5 | no |
| A0067 | Curtain wall install - L02 North | 2026-06-26 | 2026-07-13 | 17 | 10 | no |
| A0068 | Curtain wall install - L02 South | 2026-07-04 | 2026-07-21 | 17 | 10 | no |
| A0069 | Curtain wall install - L02 Core | 2026-07-04 | 2026-07-14 | 10 | 0 | yes |
| A0070 | Curtain wall install - L03 North | 2026-07-11 | 2026-08-01 | 21 | 0 | yes |
| A0071 | Curtain wall install - L03 South | 2026-07-14 | 2026-07-31 | 17 | 0 | yes |
| A0072 | Curtain wall install - L03 Core | 2026-07-12 | 2026-07-26 | 14 | 10 | no |
| A0073 | Curtain wall install - L04 North | 2026-07-12 | 2026-07-26 | 14 | 0 | yes |
| A0074 | Curtain wall install - L04 South | 2026-07-18 | 2026-07-25 | 7 | 0 | yes |
| A0075 | Curtain wall install - L04 Core | 2026-07-25 | 2026-08-06 | 12 | 10 | no |
| A0076 | Roof membrane - Roof North | 2026-07-17 | 2026-08-03 | 17 | 5 | no |
| A0077 | Roof membrane - Roof South | 2026-07-27 | 2026-08-06 | 10 | 2 | no |
| A0078 | Roof membrane - Roof Core | 2026-08-02 | 2026-08-23 | 21 | 10 | no |
| A0079 | Glazing - L00 North | 2026-08-01 | 2026-08-18 | 17 | -5 | yes |
| A0080 | Glazing - L00 South | 2026-07-29 | 2026-08-08 | 10 | 0 | yes |
| A0081 | Glazing - L00 Core | 2026-08-06 | 2026-08-13 | 7 | 0 | yes |
| A0082 | Glazing - L01 North | 2026-08-10 | 2026-08-17 | 7 | 2 | no |
| A0083 | Glazing - L01 South | 2026-08-11 | 2026-09-01 | 21 | 2 | no |
| A0084 | Glazing - L01 Core | 2026-08-10 | 2026-08-27 | 17 | 2 | no |
| A0085 | Glazing - L02 North | 2026-08-22 | 2026-09-05 | 14 | 0 | yes |
| A0086 | Glazing - L02 South | 2026-08-25 | 2026-09-04 | 10 | 2 | no |
| A0087 | Glazing - L02 Core | 2026-08-30 | 2026-09-06 | 7 | 0 | yes |
| A0088 | Glazing - L03 North | 2026-09-04 | 2026-09-11 | 7 | 0 | yes |
| A0089 | Glazing - L03 South | 2026-08-31 | 2026-09-10 | 10 | -5 | yes |
| A0090 | Glazing - L03 Core | 2026-09-01 | 2026-09-22 | 21 | 0 | yes |
| A0091 | Glazing - L04 North | 2026-09-01 | 2026-09-15 | 14 | 5 | no |
| A0092 | Glazing - L04 South | 2026-09-02 | 2026-09-09 | 7 | 0 | yes |
| A0093 | Glazing - L04 Core | 2026-09-15 | 2026-10-06 | 21 | -5 | yes |

## P3. Data quality of R02

- Blocking issues: no. The agent should continue, and repeat the warnings.
- Links checked: 290.

| Check | Severity | Found |
| --- | --- | --- |
| no_predecessor | warning | 1 |
| no_successor | warning | 1 |
| links_broken_by_dates | warning | 244 |

## P4. MEP delay

- 107 of 135 MEP activities slipped, by up to 21 days.
- In R02, the facade in each zone and level finishes 113 to 140 days before ductwork second fix starts there.

| MEP work | Slipped | Largest slip (days) |
| --- | --- | --- |
| First fix | 35 | 14 |
| Second fix | 27 | 14 |
| Testing and commissioning | 45 | 21 |

## P5. Monthly report

| Figure | Value |
| --- | --- |
| Activities compared | 291 |
| Activities that finish later | 185 |
| - Architectural | 43 |
| - Facade | 33 |
| - MEP | 107 |
| - Management | 2 |
| Open activities that finish later | 139 |
| Became critical | 105 |
| Stopped being critical | 52 |
| Latest finish | 2027-12-30 to 2028-01-14 |

Top 5 open slips:

| Activity | Name | R01 finish | R02 finish | Slip (days) | Float (days) | Critical |
| --- | --- | --- | --- | --- | --- | --- |
| A0257 | Pressure testing - L04 South | 2027-10-12 | 2027-11-02 | 21 | 0 | yes |
| A0288 | Cx witness tests - L04 Core | 2027-12-24 | 2028-01-14 | 21 | 0 | yes |
| A0256 | Pressure testing - L04 North | 2027-10-02 | 2027-10-23 | 21 | 2 | no |
| A0263 | Electrical testing - L01 South | 2027-10-18 | 2027-11-08 | 21 | 2 | no |
| A0273 | Electrical testing - L04 Core | 2027-11-17 | 2027-12-08 | 21 | 2 | no |

## P6. Early warning

2 open critical activities tie for the largest slip and lowest float. Any is correct:

| Activity | Name | R01 finish | R02 finish | Slip (days) | Float (days) | Critical |
| --- | --- | --- | --- | --- | --- | --- |
| A0257 | Pressure testing - L04 South | 2027-10-12 | 2027-11-02 | 21 | 0 | yes |
| A0288 | Cx witness tests - L04 Core | 2027-12-24 | 2028-01-14 | 21 | 0 | yes |
