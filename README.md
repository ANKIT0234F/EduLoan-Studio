# EduLoan Studio v2 — Apple-Grade Education Loan Planner

Built with **Python** and **FastHTML**, designed with macOS Sequoia / iOS 18 frosted-glass surfaces, adaptive Light & Dark appearance, high-contrast SF typography, and comprehensive education loan modeling.

## Features
- **High-Contrast macOS Sequoia UI + Adaptive Dark Mode** (persisted via `localStorage`)
- **One-Click Student Presets** (MS in USA, MBA IIM/ISB, B.Tech India, Zero-Moratorium Baseline)
- **3 Moratorium Servicing Modes**: Full Capitalization, Simple Interest Servicing (with automatic 0.5% bank rate rebate), and Fixed Token Monthly Payment
- **Prepayment & Step-Up Accelerators**: Lump-sum prepayment (Reduce Tenure vs. Reduce EMI), Annual Step-Up EMI %, and Extra Annual EMIs
- **Section 80E Tax Deduction Estimator**: Calculates 8-year interest tax shield and net effective interest cost
- **Dual Interactive Charts**: Principal/Interest Trajectory Curve + Total Cost Breakdown Ring
- **Monthly & Yearly Schedule Views + Instant CSV Export** (`/export-csv`)
- **Side-by-Side 2-Offer Comparison**: Compares APR, moratorium, processing fees, and all-in total cost

## Run Locally
```bash
pip install -r requirements.txt
python app.py
```
Open `http://localhost:5001` in your browser.
