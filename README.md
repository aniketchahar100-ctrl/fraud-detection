# Payments Reconciliation & Fraud Detection Pipeline

Synthetic Indian digital payments (UPI + cards) → reconciliation → fraud detection → dashboard.

## Quickstart (Mac)
```bash
make setup   # install packages
make data    # generate data/customers.csv, merchants.csv, payments.csv
make test    # run automatic checks
```

All settings (volumes, success rates, failure reasons, busy hours) live in `config/settings.yaml`.
