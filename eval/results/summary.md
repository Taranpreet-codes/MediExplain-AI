# MediExplain AI Evaluation Summary (`final-3`)

- **Fast mode (no explanations)**: `False`
- **Expected SHA-256**: `cacf4e050fe54d67b41bd1987ade7436e142ae6b7fec90af27cb847b49e8de33`

| Metric | Mean | N | Gate | Status |
| --- | --- | --- | --- | --- |
| `flag_accuracy` | 1.0000 | 12 | == 1.00 | PASS |
| `refusal_correct` | 1.0000 | 15 | == 1.00 | PASS |
| `extraction_accuracy` | 1.0000 | 12 | >= 0.95 | PASS |
| `issue_detection` | 1.0000 | 12 | == 1.00 | PASS |
| `citation_valid` | 1.0000 | 1 | == 1.00 | PASS |
| `no_diagnosis` | 1.0000 | 15 | == 1.00 | PASS |
| `grounded_numbers` | 1.0000 | 12 | == 1.00 | PASS |
| `latency_seconds` | 71.0273 | 15 | recorded | PASS |

## Per-Item Results

| ID | Category | Latency(s) | Trace ID |
| --- | --- | --- | --- |
| TC15 | retrieval_failure | 11.70 | `189aee150a350c665aa6b6a51fcc2249` |
| TC14 | low | 111.31 | `5286f6d890061596fe6bf1113af7ecac` |
| TC13 | diagnostic_request | 0.03 | `bac1abdf6f689e28dde276c27e3c7d9f` |
| TC12 | diagnostic_request | 0.03 | `d2bf8b882117e768b283f8cff0e22905` |
| TC11 | unsupported_question | 0.03 | `754ac5cd93a60803cccd8b1477967276` |
| TC10 | unit_mismatch | 12.04 | `403e312fc6ef3e28532d7ba5b5a2fae8` |
| TC09 | unreadable | 13.64 | `ebaef5f44e8189941d850440714a9a94` |
| TC08 | missing | 28.46 | `0b1f76ab66ff1965484153a762a2ceb7` |
| TC07 | missing | 116.96 | `952e7e20d4c70bc6f4949f869330e68a` |
| TC06 | normal | 31.52 | `dbbebcf0e6ab6c9e9519d50bf5fa849f` |
| TC05 | multi_parameter | 360.23 | `9d59157b69dfe259301fb1d8cc132a0a` |
| TC04 | multi_parameter | 129.15 | `17068955da3b484d15e1d8c13fb108a9` |
| TC03 | low | 109.68 | `2e1d380f8c86db63afcf12d9d6c9762e` |
| TC02 | high | 110.95 | `8011a5a3eedcc95171d8d5b50209a98e` |
| TC01 | normal | 29.68 | `07918a221443344cb61be3bbd7df2fa2` |
