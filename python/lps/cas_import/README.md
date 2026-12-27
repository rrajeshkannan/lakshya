# CAS Import

The LPS CAS importer validates full-history issuer-delivered CAS PDFs, adapts
parser-specific records into Lakshya Transactions, and maintains the family-wide
Transactions and Positions files. It preserves accepted Slice attribution
where the factual holding history permits it and requests review when needed.

Use the documented `python -m lps.cas_import.runner` entry point.
The [Annual Runbook](../../../docs/Lakshya_Annual_Runbook.md) is the operator's
source for setup, CAS import, attribution review, reconciliation and recovery.
It also describes the input paths and password handling.

Parser-specific details stay inside this package; synthetic tests exercise
the validation, adapter and persistence without the real family PDFs.
