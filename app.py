from fasthtml.common import *
from starlette.responses import Response
import json
import csv
import io
import math

# ---------------------------------------------------------
# 1. ADVANCED EDUCATION LOAN CALCULATION ENGINE
# ---------------------------------------------------------
def calculate_loan_schedule(
    principal: float,
    annual_rate: float,
    tenure_years: float,
    moratorium_months: int = 0,
    moratorium_mode: str = "capitalize",  # "capitalize" | "simple_interest" | "partial"
    partial_moratorium_amt: float = 2000.0,
    rate_concession_if_serviced: bool = True,
    prepayment_amount: float = 0.0,
    prepayment_month: int = 18,
    reduce_tenure: bool = True,
    annual_step_up_pct: float = 0.0,
    extra_emis_per_year: int = 0,
    tax_slab_pct: float = 20.0,
    processing_fee_pct: float = 1.0,
):
    principal = max(10000.0, float(principal))
    annual_rate = max(0.1, float(annual_rate))
    tenure_months = max(6, int(round(float(tenure_years) * 12)))
    moratorium_months = max(0, int(moratorium_months))
    prepayment_amount = max(0.0, float(prepayment_amount))
    prepayment_month = max(1, int(prepayment_month))
    annual_step_up_pct = max(0.0, min(50.0, float(annual_step_up_pct)))
    extra_emis_per_year = max(0, min(6, int(extra_emis_per_year)))
    tax_slab_pct = max(0.0, min(40.0, float(tax_slab_pct)))
    processing_fee = principal * (max(0.0, float(processing_fee_pct)) / 100.0)

    # Many banks offer a 0.5% - 1.0% interest concession if simple interest is serviced during study
    effective_annual_rate = annual_rate
    if moratorium_months > 0 and moratorium_mode == "simple_interest" and rate_concession_if_serviced:
        effective_annual_rate = max(0.5, annual_rate - 0.5)

    r = (effective_annual_rate / 12.0) / 100.0
    schedule = []
    balance = principal
    total_interest = 0.0
    total_prepaid = 0.0

    # Phase 1: Moratorium Period (Course + Grace Period)
    for m in range(1, moratorium_months + 1):
        interest = balance * r
        total_interest += interest

        if moratorium_mode == "simple_interest":
            emi_paid = interest
            principal_paid = 0.0
        elif moratorium_mode == "partial":
            emi_paid = min(float(partial_moratorium_amt), interest)
            unpaid_interest = max(0.0, interest - emi_paid)
            balance += unpaid_interest
            principal_paid = 0.0
        else:  # "capitalize"
            emi_paid = 0.0
            principal_paid = 0.0
            balance += interest

        schedule.append({
            "month": m,
            "year": math.ceil(m / 12),
            "phase": "Moratorium",
            "emi": round(emi_paid, 2),
            "principal": round(principal_paid, 2),
            "interest": round(interest, 2),
            "prepayment": 0.0,
            "balance": round(balance, 2),
        })

    # Calculate Base EMI at start of repayment
    post_moratorium_principal = balance
    if r > 0:
        emi = (
            post_moratorium_principal
            * r
            * ((1 + r) ** tenure_months)
            / (((1 + r) ** tenure_months) - 1)
        )
    else:
        emi = post_moratorium_principal / tenure_months

    base_emi = emi

    # Compute pure baseline (no prepayment, no step-up) for accurate savings comparison
    base_r = (annual_rate / 12.0) / 100.0
    base_mora_bal = principal * (1 + base_r * moratorium_months) if moratorium_mode == "capitalize" else principal
    base_mora_int = principal * base_r * moratorium_months
    if base_r > 0:
        pure_emi = base_mora_bal * base_r * ((1 + base_r) ** tenure_months) / (((1 + base_r) ** tenure_months) - 1)
    else:
        pure_emi = base_mora_bal / tenure_months
    baseline_total_interest = base_mora_int + (pure_emi * tenure_months - base_mora_bal)

    # Phase 2: Active Repayment Period
    m = moratorium_months
    max_guard = moratorium_months + tenure_months + 180
    repayment_interest_by_year = {}

    while balance > 0.5 and m < max_guard:
        m += 1
        repayment_index = m - moratorium_months
        rep_year = math.ceil(repayment_index / 12)

        # Annual Step-Up EMI at start of each new repayment year
        if annual_step_up_pct > 0 and repayment_index > 1 and (repayment_index - 1) % 12 == 0:
            emi = emi * (1.0 + annual_step_up_pct / 100.0)

        interest = balance * r
        principal_component = emi - interest

        if principal_component <= 0:
            # Safeguard if step-up/rate leaves EMI below interest
            principal_component = min(balance, emi * 0.1)

        if principal_component > balance:
            principal_component = balance
            actual_emi = principal_component + interest
        else:
            actual_emi = emi

        balance -= principal_component
        total_interest += interest
        repayment_interest_by_year[rep_year] = repayment_interest_by_year.get(rep_year, 0.0) + interest

        # Prepayments (One-time lump sum + optional annual extra EMIs at every 12th repayment month)
        prepay_this_month = 0.0
        if prepayment_amount > 0 and repayment_index == prepayment_month and balance > 0:
            lump = min(prepayment_amount, balance)
            balance -= lump
            prepay_this_month += lump

            remaining_months = tenure_months - repayment_index
            if not reduce_tenure and remaining_months > 0 and balance > 0:
                emi = (
                    balance
                    * r
                    * ((1 + r) ** remaining_months)
                    / (((1 + r) ** remaining_months) - 1)
                )

        if extra_emis_per_year > 0 and repayment_index % 12 == 0 and balance > 0:
            extra = min(emi * extra_emis_per_year, balance)
            balance -= extra
            prepay_this_month += extra

        total_prepaid += prepay_this_month

        schedule.append({
            "month": m,
            "year": math.ceil(m / 12),
            "phase": "Repayment",
            "emi": round(actual_emi, 2),
            "principal": round(principal_component, 2),
            "interest": round(interest, 2),
            "prepayment": round(prepay_this_month, 2),
            "balance": round(max(0.0, balance), 2),
        })

    # Section 80E Tax Shield (Full interest deduction for up to 8 repayment years)
    eligible_80e_interest = sum(
        amt for yr, amt in repayment_interest_by_year.items() if yr <= 8
    )
    tax_saved = eligible_80e_interest * (tax_slab_pct / 100.0)
    net_interest_after_tax = max(0.0, total_interest - tax_saved)

    # Yearly aggregation for clean summary & charts
    yearly_summary = []
    years_map = {}
    for row in schedule:
        y = row["year"]
        if y not in years_map:
            years_map[y] = {
                "year": y,
                "phase": row["phase"],
                "emi_paid": 0.0,
                "principal": 0.0,
                "interest": 0.0,
                "prepayment": 0.0,
                "end_balance": row["balance"],
            }
        years_map[y]["emi_paid"] += row["emi"]
        years_map[y]["principal"] += row["principal"]
        years_map[y]["interest"] += row["interest"]
        years_map[y]["prepayment"] += row["prepayment"]
        years_map[y]["end_balance"] = row["balance"]
        if row["phase"] == "Repayment":
            years_map[y]["phase"] = "Repayment"

    for y in sorted(years_map.keys()):
        item = years_map[y]
        yearly_summary.append({
            k: (round(v, 2) if isinstance(v, float) else v) for k, v in item.items()
        })

    total_payment = principal + total_interest + processing_fee
    interest_saved = max(0.0, baseline_total_interest - total_interest)
    months_saved = max(0, (moratorium_months + tenure_months) - len(schedule))

    return {
        "principal": round(principal, 2),
        "effective_rate": round(effective_annual_rate, 2),
        "base_emi": round(base_emi, 2),
        "final_emi": round(emi, 2),
        "total_interest": round(total_interest, 2),
        "processing_fee": round(processing_fee, 2),
        "total_payment": round(total_payment, 2),
        "interest_saved": round(interest_saved, 2),
        "months_saved": months_saved,
        "tax_saved": round(tax_saved, 2),
        "net_interest_after_tax": round(net_interest_after_tax, 2),
        "total_months": len(schedule),
        "post_moratorium_principal": round(post_moratorium_principal, 2),
        "schedule": schedule,
        "yearly_summary": yearly_summary,
    }


def fmt_curr(val: float, sym: str = "₹") -> str:
    val = float(val)
    neg = "-" if val < 0 else ""
    v = int(round(abs(val)))
    if sym == "₹":
        s = str(v)
        if len(s) <= 3:
            return f"{neg}₹{s}"
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        parts.reverse()
        return f"{neg}₹{','.join(parts)},{last3}"
    return f"{neg}${v:,}"


# ---------------------------------------------------------
# 2. CRISP APPLE SF-STYLE SVG ICONS (ZERO TACKY EMOJIS)
# ---------------------------------------------------------
def svg_icon(name: str, size: int = 18):
    icons = {
        "cap": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>',
        "sliders": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/></svg>',
        "sparkles": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3z"/></svg>',
        "shield": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>',
        "download": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
        "sun": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
        "moon": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
        "check": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
        "scale": f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="M7 21h10"/><path d="M12 3v18"/><path d="M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/></svg>',
    }
    return NotStr(icons.get(name, ""))


# ---------------------------------------------------------
# 3. APPLE SEQUOIA / iOS 18 DESIGN SYSTEM (HIGH CONTRAST)
# ---------------------------------------------------------
apple_styles = Style("""
:root {
    --bg-base: #f5f5f7;
    --bg-mesh:
        radial-gradient(at 0% 0%, rgba(0, 122, 255, 0.12) 0px, transparent 52%),
        radial-gradient(at 100% 0%, rgba(88, 86, 214, 0.10) 0px, transparent 50%),
        radial-gradient(at 85% 100%, rgba(52, 199, 89, 0.10) 0px, transparent 50%);
    --surface-glass: rgba(255, 255, 255, 0.82);
    --surface-elevated: rgba(255, 255, 255, 0.96);
    --surface-subtle: rgba(118, 118, 128, 0.08);
    --surface-subtle-hover: rgba(118, 118, 128, 0.14);
    --border-hairline: rgba(0, 0, 0, 0.08);
    --border-highlight: rgba(255, 255, 255, 0.9);
    --shadow-card:
        0 1px 2px rgba(0, 0, 0, 0.04),
        0 12px 32px -8px rgba(0, 0, 0, 0.07),
        inset 0 1px 0 var(--border-highlight);
    --text-primary: #1d1d1f;
    --text-secondary: #515154;
    --text-tertiary: #6e6e73;
    --accent-blue: #007aff;
    --accent-blue-bg: rgba(0, 122, 255, 0.11);
    --accent-green: #28cd41;
    --accent-green-text: #187928;
    --accent-green-bg: rgba(52, 199, 89, 0.13);
    --accent-orange: #ff9500;
    --accent-orange-text: #b25e00;
    --accent-orange-bg: rgba(255, 149, 0, 0.13);
    --accent-purple: #5856d6;
    --table-head-bg: rgba(245, 245, 247, 0.96);
    --spring: cubic-bezier(0.22, 1, 0.36, 1);
}

[data-theme="dark"] {
    --bg-base: #000000;
    --bg-mesh:
        radial-gradient(at 10% 0%, rgba(10, 132, 255, 0.22) 0px, transparent 50%),
        radial-gradient(at 90% 10%, rgba(94, 92, 230, 0.20) 0px, transparent 50%),
        radial-gradient(at 80% 100%, rgba(48, 209, 88, 0.12) 0px, transparent 50%);
    --surface-glass: rgba(28, 28, 30, 0.80);
    --surface-elevated: rgba(44, 44, 46, 0.92);
    --surface-subtle: rgba(118, 118, 128, 0.22);
    --surface-subtle-hover: rgba(118, 118, 128, 0.32);
    --border-hairline: rgba(255, 255, 255, 0.11);
    --border-highlight: rgba(255, 255, 255, 0.12);
    --shadow-card:
        0 18px 40px -12px rgba(0, 0, 0, 0.65),
        inset 0 1px 0 var(--border-highlight);
    --text-primary: #f5f5f7;
    --text-secondary: #aeaeb2;
    --text-tertiary: #8e8e93;
    --accent-blue: #0a84ff;
    --accent-blue-bg: rgba(10, 132, 255, 0.18);
    --accent-green: #30d158;
    --accent-green-text: #32d74b;
    --accent-green-bg: rgba(48, 209, 88, 0.18);
    --accent-orange: #ff9f0a;
    --accent-orange-text: #ffb340;
    --accent-orange-bg: rgba(255, 159, 10, 0.18);
    --accent-purple: #5e5ce6;
    --table-head-bg: rgba(28, 28, 30, 0.96);
}

*, *::before, *::after {
    box-sizing: border-box;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
}

body {
    margin: 0;
    padding: 0;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", "Helvetica Neue", sans-serif;
    background-color: var(--bg-base);
    background-image: var(--bg-mesh);
    background-attachment: fixed;
    color: var(--text-primary);
    line-height: 1.45;
    transition: background-color 0.35s ease, color 0.35s ease;
}

a {
    color: inherit;
    text-decoration: none;
}

.app-shell {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px 24px 72px;
}

/* Top Navigation Bar (macOS Toolbar Aesthetic) */
.topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 12px 18px;
    margin-bottom: 24px;
    background: var(--surface-glass);
    backdrop-filter: blur(28px) saturate(190%);
    -webkit-backdrop-filter: blur(28px) saturate(190%);
    border: 1px solid var(--border-hairline);
    border-radius: 20px;
    box-shadow: var(--shadow-card);
}

.brand {
    display: flex;
    align-items: center;
    gap: 13px;
}

.brand-mark {
    width: 40px;
    height: 40px;
    border-radius: 11px;
    background: linear-gradient(145deg, #007aff 0%, #5856d6 100%);
    color: #ffffff;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 6px 16px rgba(0, 122, 255, 0.28);
}

.brand-name {
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: var(--text-primary);
    margin: 0;
}

.brand-sub {
    font-size: 12.5px;
    color: var(--text-secondary);
    margin: 1px 0 0;
}

.toolbar-actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
}

/* Native Apple Segmented Control */
.segmented {
    display: inline-flex;
    align-items: center;
    background: var(--surface-subtle);
    padding: 3px;
    border-radius: 11px;
    border: 1px solid var(--border-hairline);
}

.seg-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 7px 15px;
    border-radius: 8.5px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-secondary);
    background: transparent;
    border: none;
    cursor: pointer;
    transition: all 0.25s var(--spring);
}

.seg-item:hover {
    color: var(--text-primary);
}

.seg-item.active {
    background: var(--surface-elevated);
    color: var(--text-primary);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.10), 0 0 0 0.5px var(--border-hairline);
}

.icon-pill-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 8px 13px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
    background: var(--surface-subtle);
    border: 1px solid var(--border-hairline);
    cursor: pointer;
    transition: all 0.2s var(--spring);
}

.icon-pill-btn:hover {
    background: var(--surface-subtle-hover);
    transform: translateY(-1px);
}

/* Scenario Preset Bar */
.preset-bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 22px;
}

.preset-label {
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-tertiary);
    margin-right: 4px;
}

.preset-chip {
    padding: 6px 13px;
    border-radius: 99px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--text-primary);
    background: var(--surface-glass);
    border: 1px solid var(--border-hairline);
    backdrop-filter: blur(12px);
    cursor: pointer;
    transition: all 0.22s var(--spring);
}

.preset-chip:hover {
    border-color: var(--accent-blue);
    color: var(--accent-blue);
    transform: translateY(-1px);
}

/* Core Two-Column Layout */
.workspace-grid {
    display: grid;
    grid-template-columns: 400px minmax(0, 1fr);
    gap: 24px;
    align-items: start;
}

@media (max-width: 980px) {
    .workspace-grid { grid-template-columns: 1fr; }
}

/* Frosted Glass Surface */
.card {
    background: var(--surface-glass);
    backdrop-filter: blur(28px) saturate(190%);
    -webkit-backdrop-filter: blur(28px) saturate(190%);
    border: 1px solid var(--border-hairline);
    border-radius: 22px;
    padding: 22px;
    box-shadow: var(--shadow-card);
    animation: cardEnter 0.45s var(--spring);
}

@keyframes cardEnter {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
}

.card-title {
    font-size: 16px;
    font-weight: 700;
    letter-spacing: -0.015em;
    color: var(--text-primary);
    margin: 0 0 4px;
    display: flex;
    align-items: center;
    gap: 8px;
}

.card-desc {
    font-size: 12.5px;
    color: var(--text-secondary);
    margin: 0 0 18px;
}

/* Accordion / Inspector Groups (macOS Inspector Style) */
details.inspector-group {
    border-top: 1px solid var(--border-hairline);
    padding-top: 14px;
    margin-top: 14px;
}

details.inspector-group summary {
    list-style: none;
    cursor: pointer;
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 4px 0 10px;
    user-select: none;
}

details.inspector-group summary::-webkit-details-marker {
    display: none;
}

.badge-tag {
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 6px;
    background: var(--accent-blue-bg);
    color: var(--accent-blue);
}

/* Controls & Sliders */
.field {
    margin-bottom: 16px;
}

.field-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 7px;
}

.field-top label {
    font-size: 13.5px;
    font-weight: 500;
    color: var(--text-primary);
}

.num-box {
    width: 118px;
    padding: 6px 10px;
    border-radius: 9px;
    border: 1px solid var(--border-hairline);
    background: var(--surface-elevated);
    color: var(--accent-blue);
    font-size: 13.5px;
    font-weight: 700;
    text-align: right;
    font-variant-numeric: tabular-nums;
    transition: border-color 0.2s, box-shadow 0.2s;
}

.num-box:focus {
    outline: none;
    border-color: var(--accent-blue);
    box-shadow: 0 0 0 3px var(--accent-blue-bg);
}

select.apple-select {
    width: 100%;
    padding: 9px 12px;
    border-radius: 10px;
    border: 1px solid var(--border-hairline);
    background: var(--surface-elevated);
    color: var(--text-primary);
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
}

select.apple-select:focus {
    outline: none;
    border-color: var(--accent-blue);
}

input[type="range"] {
    -webkit-appearance: none;
    width: 100%;
    height: 5px;
    border-radius: 99px;
    background: var(--surface-subtle-hover);
    outline: none;
}

input[type="range"]::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: #ffffff;
    border: 0.5px solid rgba(0, 0, 0, 0.14);
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.22);
    cursor: pointer;
    transition: transform 0.16s var(--spring);
}

input[type="range"]::-webkit-slider-thumb:hover {
    transform: scale(1.14);
}

/* Native iOS Toggle Switch */
.toggle-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 12px;
    border-radius: 11px;
    background: var(--surface-subtle);
    margin-bottom: 12px;
}

.toggle-row span {
    font-size: 13px;
    font-weight: 500;
    color: var(--text-primary);
}

.switch {
    position: relative;
    flex-shrink: 0;
    width: 42px;
    height: 25px;
}
.switch input { opacity: 0; width: 0; height: 0; }
.switch-track {
    position: absolute;
    inset: 0;
    border-radius: 99px;
    background: rgba(120, 120, 128, 0.34);
    transition: background 0.25s var(--spring);
    cursor: pointer;
}
.switch-track::after {
    content: "";
    position: absolute;
    top: 2px;
    left: 2px;
    width: 21px;
    height: 21px;
    border-radius: 50%;
    background: #ffffff;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.22);
    transition: transform 0.25s var(--spring);
}
.switch input:checked + .switch-track {
    background: var(--accent-green);
}
.switch input:checked + .switch-track::after {
    transform: translateX(17px);
}

/* Apple Wallet / Health Hero Summary Strip */
.kpi-strip {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 14px;
    margin-bottom: 20px;
}

@media (max-width: 1140px) {
    .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

.kpi-box {
    background: var(--surface-glass);
    backdrop-filter: blur(24px);
    border: 1px solid var(--border-hairline);
    border-radius: 18px;
    padding: 16px 18px;
    box-shadow: var(--shadow-card);
    transition: transform 0.22s var(--spring);
}

.kpi-box:hover {
    transform: translateY(-2px);
}

.kpi-title {
    font-size: 11.5px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--text-secondary);
    margin-bottom: 6px;
}

.kpi-num {
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: var(--text-primary);
    font-variant-numeric: tabular-nums;
}

.kpi-meta {
    font-size: 11.5px;
    color: var(--text-secondary);
    margin-top: 4px;
}

/* Callout Insight Banner */
.insight-banner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    padding: 13px 16px;
    border-radius: 14px;
    background: var(--accent-green-bg);
    border: 1px solid rgba(52, 199, 89, 0.30);
    color: var(--accent-green-text);
    font-size: 13px;
    font-weight: 500;
    margin-bottom: 18px;
}

/* Charts Layout */
.charts-grid {
    display: grid;
    grid-template-columns: 1.65fr 1fr;
    gap: 18px;
    margin-bottom: 20px;
}

@media (max-width: 780px) {
    .charts-grid { grid-template-columns: 1fr; }
}

/* Data Table (macOS Numbers / Finder List Style) */
.table-header-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    margin-bottom: 14px;
}

.table-scroll {
    max-height: 380px;
    overflow-y: auto;
    border-radius: 14px;
    border: 1px solid var(--border-hairline);
    background: var(--surface-elevated);
}

table.apple-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
    font-variant-numeric: tabular-nums;
}

table.apple-table th {
    position: sticky;
    top: 0;
    z-index: 2;
    background: var(--table-head-bg);
    backdrop-filter: blur(12px);
    color: var(--text-secondary);
    font-size: 11.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    padding: 11px 14px;
    text-align: right;
    border-bottom: 1px solid var(--border-hairline);
}

table.apple-table th:nth-child(1),
table.apple-table td:nth-child(1),
table.apple-table th:nth-child(2),
table.apple-table td:nth-child(2) {
    text-align: left;
}

table.apple-table td {
    padding: 10px 14px;
    text-align: right;
    color: var(--text-primary);
    border-bottom: 1px solid var(--border-hairline);
}

table.apple-table tbody tr:hover td {
    background: var(--accent-blue-bg);
}

.pill-status {
    display: inline-block;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 6px;
}
.pill-mora { background: var(--accent-orange-bg); color: var(--accent-orange-text); }
.pill-rep { background: var(--accent-green-bg); color: var(--accent-green-text); }

/* Compare Grid */
.compare-two-col {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
}
@media (max-width: 780px) {
    .compare-two-col { grid-template-columns: 1fr; }
}

.winner-tag {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px 10px;
    border-radius: 99px;
    background: var(--accent-green);
    color: #ffffff;
    font-size: 11.5px;
    font-weight: 700;
}

.hidden-view { display: none; }
""")

chart_cdn = Script(src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js")

client_js = Script("""
// Theme Persistence (Light / Dark Mode like macOS Sequoia)
(function initTheme() {
    const saved = localStorage.getItem('eduloan_theme') || 'light';
    document.documentElement.setAttribute('data-theme', saved);
})();

function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'light';
    const next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('eduloan_theme', next);
    if (window.lastChartPayload) {
        renderAllCharts(...window.lastChartPayload);
    }
}

function linkPair(sourceId, targetId) {
    const src = document.getElementById(sourceId);
    const tgt = document.getElementById(targetId);
    if (src && tgt) tgt.value = src.value;
}

function applyPreset(amt, rate, yrs, mora, prepay, prepayMonth) {
    const pairs = [
        ['amount_num', 'amount_slider', amt],
        ['rate_num', 'rate_slider', rate],
        ['years_num', 'years_slider', yrs],
        ['mora_num', 'mora_slider', mora],
        ['prepay_num', 'prepay_slider', prepay],
    ];
    pairs.forEach(([nId, sId, val]) => {
        const n = document.getElementById(nId);
        const s = document.getElementById(sId);
        if (n) n.value = val;
        if (s) s.value = val;
    });
    const pm = document.getElementById('prepay_m');
    if (pm) pm.value = prepayMonth;
    const form = document.getElementById('planner-form');
    if (form && window.htmx) htmx.trigger(form, 'change');
}

function switchScheduleGranularity(mode) {
    const mView = document.getElementById('monthly-table-wrap');
    const yView = document.getElementById('yearly-table-wrap');
    const bM = document.getElementById('btn-monthly');
    const bY = document.getElementById('btn-yearly');
    if (!mView || !yView) return;
    if (mode === 'yearly') {
        mView.classList.add('hidden-view');
        yView.classList.remove('hidden-view');
        bY.classList.add('active');
        bM.classList.remove('active');
    } else {
        yView.classList.add('hidden-view');
        mView.classList.remove('hidden-view');
        bM.classList.add('active');
        bY.classList.remove('active');
    }
}

window.trajectoryChart = null;
window.breakdownChart = null;

function renderAllCharts(labels, balances, cumInterest, principalTotal, interestTotal, feeTotal, sym) {
    window.lastChartPayload = [labels, balances, cumInterest, principalTotal, interestTotal, feeTotal, sym];
    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    const textColor = isDark ? '#aeaeb2' : '#515154';
    const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.06)';
    const blue = isDark ? '#0a84ff' : '#007aff';
    const orange = isDark ? '#ff9f0a' : '#ff9500';
    const purple = isDark ? '#5e5ce6' : '#5856d6';

    const ctx1 = document.getElementById('trajectoryChart');
    if (ctx1) {
        if (window.trajectoryChart) window.trajectoryChart.destroy();
        const grad = ctx1.getContext('2d').createLinearGradient(0, 0, 0, 250);
        grad.addColorStop(0, isDark ? 'rgba(10, 132, 255, 0.34)' : 'rgba(0, 122, 255, 0.24)');
        grad.addColorStop(1, 'rgba(0, 122, 255, 0.0)');

        window.trajectoryChart = new Chart(ctx1, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [
                    {
                        label: 'Outstanding Balance',
                        data: balances,
                        borderColor: blue,
                        backgroundColor: grad,
                        borderWidth: 2.5,
                        fill: true,
                        tension: 0.32,
                        pointRadius: 0,
                        pointHoverRadius: 5,
                    },
                    {
                        label: 'Cumulative Interest',
                        data: cumInterest,
                        borderColor: orange,
                        borderWidth: 2,
                        borderDash: [5, 4],
                        fill: false,
                        tension: 0.32,
                        pointRadius: 0,
                        pointHoverRadius: 5,
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: {
                        labels: {
                            color: textColor,
                            usePointStyle: true,
                            boxWidth: 8,
                            font: { family: '-apple-system, sans-serif', size: 12, weight: '600' }
                        }
                    },
                    tooltip: {
                        backgroundColor: isDark ? 'rgba(44,44,46,0.95)' : 'rgba(29,29,31,0.92)',
                        padding: 12,
                        cornerRadius: 12,
                        callbacks: {
                            label: (c) => `${c.dataset.label}: ${sym}${Math.round(c.parsed.y).toLocaleString()}`
                        }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { color: textColor, maxTicksLimit: 9, font: { size: 11 } }
                    },
                    y: {
                        grid: { color: gridColor },
                        ticks: {
                            color: textColor,
                            font: { size: 11 },
                            callback: (v) => {
                                if (sym === '₹' && v >= 100000) return '₹' + (v / 100000).toFixed(1) + 'L';
                                if (v >= 1000) return sym + (v / 1000).toFixed(0) + 'k';
                                return sym + v;
                            }
                        }
                    }
                }
            }
        });
    }

    const ctx2 = document.getElementById('breakdownChart');
    if (ctx2) {
        if (window.breakdownChart) window.breakdownChart.destroy();
        window.breakdownChart = new Chart(ctx2, {
            type: 'doughnut',
            data: {
                labels: ['Principal', 'Total Interest', 'Processing Fee'],
                datasets: [{
                    data: [principalTotal, interestTotal, feeTotal],
                    backgroundColor: [blue, orange, purple],
                    borderWidth: 0,
                    hoverOffset: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '70%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            color: textColor,
                            usePointStyle: true,
                            boxWidth: 8,
                            padding: 14,
                            font: { family: '-apple-system, sans-serif', size: 12, weight: '600' }
                        }
                    },
                    tooltip: {
                        backgroundColor: isDark ? 'rgba(44,44,46,0.95)' : 'rgba(29,29,31,0.92)',
                        padding: 11,
                        cornerRadius: 10,
                        callbacks: {
                            label: (c) => `${c.label}: ${sym}${Math.round(c.parsed).toLocaleString()}`
                        }
                    }
                }
            }
        });
    }
}
""")

app, rt = fast_app(hdrs=(apple_styles, chart_cdn, client_js))


# ---------------------------------------------------------
# 4. UI COMPONENTS
# ---------------------------------------------------------
def render_results_panel(data: dict, sym: str = "₹", query_params: str = ""):
    sched = data["schedule"]
    yearly = data["yearly_summary"]

    labels = [f"M{r['month']}" for r in sched]
    balances = [r["balance"] for r in sched]
    cum_interest = []
    acc = 0.0
    for r in sched:
        acc += r["interest"]
        cum_interest.append(round(acc, 2))

    # Monthly table rows
    monthly_rows = []
    for r in sched:
        pill = "pill-mora" if r["phase"] == "Moratorium" else "pill-rep"
        prepay_txt = fmt_curr(r["prepayment"], sym) if r["prepayment"] > 0 else "—"
        monthly_rows.append(
            Tr(
                Td(f"Month {r['month']}", style="font-weight:600;"),
                Td(Span(r["phase"], cls=f"pill-status {pill}")),
                Td(fmt_curr(r["emi"], sym)),
                Td(fmt_curr(r["principal"], sym), style="color:var(--accent-blue);font-weight:600;"),
                Td(fmt_curr(r["interest"], sym), style="color:var(--accent-orange-text);"),
                Td(prepay_txt, style="color:var(--accent-green-text);font-weight:600;"),
                Td(fmt_curr(r["balance"], sym), style="font-weight:700;"),
            )
        )

    # Yearly table rows
    yearly_rows = []
    for y in yearly:
        pill = "pill-mora" if y["phase"] == "Moratorium" else "pill-rep"
        prepay_txt = fmt_curr(y["prepayment"], sym) if y["prepayment"] > 0 else "—"
        yearly_rows.append(
            Tr(
                Td(f"Year {y['year']}", style="font-weight:600;"),
                Td(Span(y["phase"], cls=f"pill-status {pill}")),
                Td(fmt_curr(y["emi_paid"], sym)),
                Td(fmt_curr(y["principal"], sym), style="color:var(--accent-blue);font-weight:600;"),
                Td(fmt_curr(y["interest"], sym), style="color:var(--accent-orange-text);"),
                Td(prepay_txt, style="color:var(--accent-green-text);font-weight:600;"),
                Td(fmt_curr(y["end_balance"], sym), style="font-weight:700;"),
            )
        )

    # Dynamic Optimization Insight Banner
    insights = []
    if data["interest_saved"] > 0:
        insights.append(
            f"Strategy saves {fmt_curr(data['interest_saved'], sym)} in interest and cuts tenure by {data['months_saved']} months."
        )
    if data["tax_saved"] > 0:
        insights.append(
            f"Section 80E Tax Shield estimates {fmt_curr(data['tax_saved'], sym)} saved over 8 years (Net Interest: {fmt_curr(data['net_interest_after_tax'], sym)})."
        )

    insight_box = ""
    if insights:
        insight_box = Div(
            Div(
                svg_icon("shield", 18),
                Span(" · ".join(insights)),
                style="display:flex;align-items:center;gap:10px;",
            ),
            cls="insight-banner",
        )

    chart_js_call = Script(
        f"renderAllCharts({json.dumps(labels)}, {json.dumps(balances)}, {json.dumps(cum_interest)}, "
        f"{data['principal']}, {data['total_interest']}, {data['processing_fee']}, {json.dumps(sym)});"
    )

    return Div(
        insight_box,
        # 4 Hero KPI Cards
        Div(
            Div(
                Div("Monthly EMI", cls="kpi-title"),
                Div(fmt_curr(data["base_emi"], sym), cls="kpi-num", style="color:var(--accent-blue);"),
                Div(
                    f"Effective Rate: {data['effective_rate']}% p.a.",
                    cls="kpi-meta",
                ),
                cls="kpi-box",
            ),
            Div(
                Div("Total Interest", cls="kpi-title"),
                Div(fmt_curr(data["total_interest"], sym), cls="kpi-num", style="color:var(--accent-orange-text);"),
                Div(
                    f"Post-mora principal: {fmt_curr(data['post_moratorium_principal'], sym)}",
                    cls="kpi-meta",
                ),
                cls="kpi-box",
            ),
            Div(
                Div("80E Tax Savings", cls="kpi-title"),
                Div(fmt_curr(data["tax_saved"], sym), cls="kpi-num", style="color:var(--accent-green-text);"),
                Div(
                    f"Net interest: {fmt_curr(data['net_interest_after_tax'], sym)}",
                    cls="kpi-meta",
                ),
                cls="kpi-box",
            ),
            Div(
                Div("Total Cost", cls="kpi-title"),
                Div(fmt_curr(data["total_payment"], sym), cls="kpi-num"),
                Div(
                    f"{data['total_months']} months · Incl. {fmt_curr(data['processing_fee'], sym)} fee",
                    cls="kpi-meta",
                ),
                cls="kpi-box",
            ),
            cls="kpi-strip",
        ),
        # Dual Charts Row
        Div(
            Div(
                H3("Amortization & Interest Curve", cls="card-title"),
                P("Principal payoff trajectory vs. cumulative interest accrued.", cls="card-desc"),
                Div(Canvas(id="trajectoryChart"), style="height:245px;width:100%;"),
                cls="card",
            ),
            Div(
                H3("Total Cost Breakdown", cls="card-title"),
                P("Share of principal, interest & bank fees.", cls="card-desc"),
                Div(Canvas(id="breakdownChart"), style="height:245px;width:100%;"),
                cls="card",
            ),
            cls="charts-grid",
        ),
        # Schedule Card with Monthly/Yearly Switcher & CSV Export
        Div(
            Div(
                Div(
                    H3("Repayment Schedule", cls="card-title", style="margin:0;"),
                    P("Detailed breakdown across moratorium and active repayment phases.", cls="card-desc", style="margin:2px 0 0;"),
                ),
                Div(
                    Div(
                        Button("Monthly", id="btn-monthly", type="button", cls="seg-item active", onclick="switchScheduleGranularity('monthly')"),
                        Button("Yearly", id="btn-yearly", type="button", cls="seg-item", onclick="switchScheduleGranularity('yearly')"),
                        cls="segmented",
                    ),
                    A(
                        svg_icon("download", 15),
                        Span("Export CSV"),
                        href=f"/export-csv?{query_params}",
                        cls="icon-pill-btn",
                    ),
                    style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;",
                ),
                cls="table-header-bar",
            ),
            Div(
                Table(
                    Thead(
                        Tr(
                            Th("Period"),
                            Th("Phase"),
                            Th("EMI Paid"),
                            Th("Principal"),
                            Th("Interest"),
                            Th("Prepayment"),
                            Th("Balance"),
                        )
                    ),
                    Tbody(*monthly_rows),
                    cls="apple-table",
                ),
                id="monthly-table-wrap",
                cls="table-scroll",
            ),
            Div(
                Table(
                    Thead(
                        Tr(
                            Th("Year"),
                            Th("Phase"),
                            Th("Total EMI"),
                            Th("Principal Paid"),
                            Th("Interest Paid"),
                            Th("Prepaid"),
                            Th("Year-End Balance"),
                        )
                    ),
                    Tbody(*yearly_rows),
                    cls="apple-table",
                ),
                id="yearly-table-wrap",
                cls="table-scroll hidden-view",
            ),
            cls="card",
        ),
        chart_js_call,
        id="results-container",
    )


def render_planner_view(sym: str = "₹"):
    default_params = dict(
        principal=1500000,
        annual_rate=9.5,
        tenure_years=10,
        moratorium_months=12,
        moratorium_mode="capitalize",
        partial_moratorium_amt=2500,
        rate_concession_if_serviced=True,
        prepayment_amount=100000,
        prepayment_month=18,
        reduce_tenure=True,
        annual_step_up_pct=5.0,
        extra_emis_per_year=0,
        tax_slab_pct=20.0,
        processing_fee_pct=1.0,
    )
    default_data = calculate_loan_schedule(**default_params)
    default_qs = f"principal=1500000&annual_rate=9.5&tenure_years=10&moratorium_months=12&moratorium_mode=capitalize&prepayment_amount=100000&prepayment_month=18&reduce_tenure=true&annual_step_up_pct=5&tax_slab_pct=20&processing_fee_pct=1&sym={sym}"

    presets = Div(
        Span("Quick Presets", cls="preset-label"),
        Button("MS in USA (₹40L · 10.5%)", type="button", cls="preset-chip", onclick="applyPreset(4000000, 10.5, 12, 24, 300000, 12)"),
        Button("MBA IIM / ISB (₹25L · 8.65%)", type="button", cls="preset-chip", onclick="applyPreset(2500000, 8.65, 10, 24, 200000, 12)"),
        Button("B.Tech India (₹12L · 9.2%)", type="button", cls="preset-chip", onclick="applyPreset(1200000, 9.2, 8, 48, 100000, 12)"),
        Button("Zero Moratorium Baseline", type="button", cls="preset-chip", onclick="applyPreset(1500000, 9.5, 10, 0, 0, 12)"),
        cls="preset-bar",
    )

    inspector_form = Form(
        Div(svg_icon("sliders", 17), Span("Loan Configuration"), cls="card-title"),
        P("Adjust parameters to simulate real-time repayment outcomes.", cls="card-desc"),

        # Core Loan Fields
        Div(
            Div(
                Label("Loan Principal", fr="amount_num"),
                Input(
                    type="number", id="amount_num", name="principal", value="1500000",
                    min="50000", max="15000000", step="25000", cls="num-box",
                    oninput="linkPair('amount_num','amount_slider')",
                ),
                cls="field-top",
            ),
            Input(
                type="range", id="amount_slider", min="100000", max="8000000", step="50000", value="1500000",
                oninput="linkPair('amount_slider','amount_num')",
            ),
            cls="field",
        ),
        Div(
            Div(
                Label("Interest Rate (% p.a.)", fr="rate_num"),
                Input(
                    type="number", id="rate_num", name="annual_rate", value="9.5",
                    min="1", max="24", step="0.05", cls="num-box",
                    oninput="linkPair('rate_num','rate_slider')",
                ),
                cls="field-top",
            ),
            Input(
                type="range", id="rate_slider", min="6", max="16", step="0.1", value="9.5",
                oninput="linkPair('rate_slider','rate_num')",
            ),
            cls="field",
        ),
        Div(
            Div(
                Label("Repayment Tenure (Years)", fr="years_num"),
                Input(
                    type="number", id="years_num", name="tenure_years", value="10",
                    min="1", max="20", step="1", cls="num-box",
                    oninput="linkPair('years_num','years_slider')",
                ),
                cls="field-top",
            ),
            Input(
                type="range", id="years_slider", min="1", max="15", step="1", value="10",
                oninput="linkPair('years_slider','years_num')",
            ),
            cls="field",
        ),

        # Moratorium Inspector Group
        Details(
            Summary(
                Span("Moratorium & Study Period"),
                Span("Study + Grace", cls="badge-tag"),
            ),
            Div(
                Div(
                    Label("Moratorium Duration (Months)", fr="mora_num"),
                    Input(
                        type="number", id="mora_num", name="moratorium_months", value="12",
                        min="0", max="60", step="1", cls="num-box",
                        oninput="linkPair('mora_num','mora_slider')",
                    ),
                    cls="field-top",
                ),
                Input(
                    type="range", id="mora_slider", min="0", max="48", step="3", value="12",
                    oninput="linkPair('mora_slider','mora_num')",
                ),
                cls="field",
            ),
            Div(
                Div(Label("During Study Period"), cls="field-top"),
                Select(
                    Option("No Payment (Interest Capitalizes)", value="capitalize", selected=True),
                    Option("Pay Simple Interest (-0.5% Rate Rebate)", value="simple_interest"),
                    Option("Pay Fixed Token Amount Monthly", value="partial"),
                    name="moratorium_mode",
                    cls="apple-select",
                ),
                cls="field",
            ),
            Div(
                Div(
                    Label("Token Monthly Payment", fr="partial_amt"),
                    Input(
                        type="number", id="partial_amt", name="partial_moratorium_amt", value="2500",
                        min="500", max="50000", step="500", cls="num-box",
                    ),
                    cls="field-top",
                ),
                cls="field",
            ),
            open=True,
            cls="inspector-group",
        ),

        # Prepayment & Step-Up Accelerator Group
        Details(
            Summary(
                Span("Prepayment & EMI Accelerators"),
                Span("Interest Saver", cls="badge-tag"),
            ),
            Div(
                Div(
                    Label("One-Time Lump-Sum Prepayment", fr="prepay_num"),
                    Input(
                        type="number", id="prepay_num", name="prepayment_amount", value="100000",
                        min="0", max="10000000", step="10000", cls="num-box",
                        oninput="linkPair('prepay_num','prepay_slider')",
                    ),
                    cls="field-top",
                ),
                Input(
                    type="range", id="prepay_slider", min="0", max="1500000", step="25000", value="100000",
                    oninput="linkPair('prepay_slider','prepay_num')",
                ),
                cls="field",
            ),
            Div(
                Div(
                    Label("Prepay in Repayment Month #", fr="prepay_m"),
                    Input(
                        type="number", id="prepay_m", name="prepayment_month", value="18",
                        min="1", max="240", step="1", cls="num-box",
                    ),
                    cls="field-top",
                ),
                cls="field",
            ),
            Div(
                Span("Reduce Tenure (vs. Lower Monthly EMI)"),
                Label(
                    Input(type="checkbox", name="reduce_tenure", value="true", checked=True),
                    Span(cls="switch-track"),
                    cls="switch",
                ),
                cls="toggle-row",
            ),
            Div(
                Div(
                    Label("Annual EMI Step-Up (%)", fr="stepup_num"),
                    Input(
                        type="number", id="stepup_num", name="annual_step_up_pct", value="5",
                        min="0", max="30", step="1", cls="num-box",
                    ),
                    cls="field-top",
                ),
                cls="field",
            ),
            Div(
                Div(
                    Label("Extra EMIs Paid Every Year", fr="extra_emi"),
                    Input(
                        type="number", id="extra_emi", name="extra_emis_per_year", value="0",
                        min="0", max="4", step="1", cls="num-box",
                    ),
                    cls="field-top",
                ),
                cls="field",
            ),
            open=True,
            cls="inspector-group",
        ),

        # Tax Shield & Fees Group
        Details(
            Summary(
                Span("Section 80E Tax & Bank Fees"),
                Span("Net Cost", cls="badge-tag"),
            ),
            Div(
                Div(
                    Label("Income Tax Slab (%)", fr="tax_slab"),
                    Select(
                        Option("0% (Exempt)", value="0"),
                        Option("10% Slab", value="10"),
                        Option("20% Slab", value="20", selected=True),
                        Option("30% Slab", value="30"),
                        id="tax_slab",
                        name="tax_slab_pct",
                        cls="apple-select",
                    ),
                    cls="field-top",
                ),
                cls="field",
            ),
            Div(
                Div(
                    Label("Bank Processing Fee (%)", fr="proc_fee"),
                    Input(
                        type="number", id="proc_fee", name="processing_fee_pct", value="1.0",
                        min="0", max="5", step="0.25", cls="num-box",
                    ),
                    cls="field-top",
                ),
                cls="field",
            ),
            cls="inspector-group",
        ),

        Input(type="hidden", name="sym", value=sym),
        id="planner-form",
        cls="card",
        hx_post="/calculate",
        hx_target="#results-container",
        hx_swap="outerHTML",
        hx_trigger="input delay:140ms, change",
    )

    return Div(
        presets,
        Div(
            inspector_form,
            render_results_panel(default_data, sym, default_qs),
            cls="workspace-grid",
        ),
    )


def render_compare_results(
    amt_a=1500000, rate_a=8.85, yrs_a=10, mora_a=12, fee_a=0.5,
    amt_b=1500000, rate_b=10.40, yrs_b=10, mora_b=12, fee_b=1.5,
    sym="₹"
):
    res_a = calculate_loan_schedule(amt_a, rate_a, yrs_a, mora_a, processing_fee_pct=fee_a)
    res_b = calculate_loan_schedule(amt_b, rate_b, yrs_b, mora_b, processing_fee_pct=fee_b)

    a_wins = res_a["total_payment"] <= res_b["total_payment"]
    diff_total = abs(res_a["total_payment"] - res_b["total_payment"])
    diff_emi = abs(res_a["base_emi"] - res_b["base_emi"])

    def offer_card(title, subtitle, res, is_winner, accent):
        return Div(
            Div(
                Div(
                    H3(title, style=f"margin:0;font-size:18px;color:{accent};"),
                    P(subtitle, style="margin:2px 0 0;font-size:12.5px;color:var(--text-secondary);"),
                ),
                Span(svg_icon("check", 13), Span("Lowest Total Cost"), cls="winner-tag") if is_winner else Span(),
                style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:18px;",
            ),
            Div(
                Div(
                    Div("Monthly EMI", cls="kpi-title"),
                    Div(fmt_curr(res["base_emi"], sym), cls="kpi-num"),
                    cls="kpi-box",
                ),
                Div(
                    Div("Total Interest", cls="kpi-title"),
                    Div(fmt_curr(res["total_interest"], sym), cls="kpi-num", style="color:var(--accent-orange-text);"),
                    cls="kpi-box",
                ),
                Div(
                    Div("Upfront Processing Fee", cls="kpi-title"),
                    Div(fmt_curr(res["processing_fee"], sym), cls="kpi-num"),
                    cls="kpi-box",
                ),
                Div(
                    Div("All-In Total Payable", cls="kpi-title"),
                    Div(fmt_curr(res["total_payment"], sym), cls="kpi-num", style=f"color:{accent};"),
                    cls="kpi-box",
                ),
                style="display:grid;grid-template-columns:1fr 1fr;gap:12px;",
            ),
            cls="card",
        )

    winner_label = "Offer A (Public Sector Bank)" if a_wins else "Offer B (Private / NBFC)"
    verdict = Div(
        Div(
            svg_icon("scale", 18),
            Span(f"{winner_label} saves {fmt_curr(diff_total, sym)} in total outflow ({fmt_curr(diff_emi, sym)}/month EMI difference)."),
            style="display:flex;align-items:center;gap:10px;",
        ),
        cls="insight-banner",
    )

    return Div(
        verdict,
        Div(
            offer_card("Offer A", "Public Sector Bank", res_a, a_wins, "var(--accent-blue)"),
            offer_card("Offer B", "Private Bank / NBFC", res_b, not a_wins, "var(--accent-purple)"),
            cls="compare-two-col",
        ),
        id="compare-results",
    )


def render_compare_view(sym: str = "₹"):
    return Div(
        Form(
            Div(
                Div(
                    H3("Offer A · Public Sector Bank", cls="card-title", style="color:var(--accent-blue);"),
                    P("Typically lower interest rates with collateral/co-signer.", cls="card-desc"),
                    Div(Label("Loan Amount"), Input(type="number", name="amt_a", value="1500000", cls="num-box", style="width:140px;"), cls="field-top"),
                    Div(Label("Interest Rate (% p.a.)"), Input(type="number", step="0.05", name="rate_a", value="8.85", cls="num-box"), cls="field-top"),
                    Div(Label("Tenure (Years)"), Input(type="number", name="yrs_a", value="10", cls="num-box"), cls="field-top"),
                    Div(Label("Moratorium (Months)"), Input(type="number", name="mora_a", value="12", cls="num-box"), cls="field-top"),
                    Div(Label("Processing Fee (%)"), Input(type="number", step="0.1", name="fee_a", value="0.5", cls="num-box"), cls="field-top"),
                    cls="card",
                ),
                Div(
                    H3("Offer B · Private Bank / NBFC", cls="card-title", style="color:var(--accent-purple);"),
                    P("Faster sanction, often higher APR and origination fees.", cls="card-desc"),
                    Div(Label("Loan Amount"), Input(type="number", name="amt_b", value="1500000", cls="num-box", style="width:140px;"), cls="field-top"),
                    Div(Label("Interest Rate (% p.a.)"), Input(type="number", step="0.05", name="rate_b", value="10.40", cls="num-box"), cls="field-top"),
                    Div(Label("Tenure (Years)"), Input(type="number", name="yrs_b", value="10", cls="num-box"), cls="field-top"),
                    Div(Label("Moratorium (Months)"), Input(type="number", name="mora_b", value="12", cls="num-box"), cls="field-top"),
                    Div(Label("Processing Fee (%)"), Input(type="number", step="0.1", name="fee_b", value="1.5", cls="num-box"), cls="field-top"),
                    cls="card",
                ),
                cls="compare-two-col",
                style="margin-bottom:20px;",
            ),
            Input(type="hidden", name="sym", value=sym),
            hx_post="/compare-calc",
            hx_target="#compare-results",
            hx_swap="outerHTML",
            hx_trigger="input delay:150ms, change",
        ),
        render_compare_results(sym=sym),
    )


# ---------------------------------------------------------
# 5. ROUTES
# ---------------------------------------------------------
@rt("/")
def get(tab: str = "planner", sym: str = "₹"):
    view = render_planner_view(sym) if tab == "planner" else render_compare_view(sym)
    next_sym = "$" if sym == "₹" else "₹"

    return Title("EduLoan Studio — Education Loan & Moratorium Planner"), Div(
        Header(
            Div(
                Div(svg_icon("cap", 21), cls="brand-mark"),
                Div(
                    H1("EduLoan Studio", cls="brand-name"),
                    P("Education Loan EMI, Moratorium & Prepayment Planner", cls="brand-sub"),
                ),
                cls="brand",
            ),
            Div(
                Nav(
                    A(
                        "EMI & Prepayment",
                        href=f"/?tab=planner&sym={sym}",
                        cls=f"seg-item {'active' if tab == 'planner' else ''}",
                    ),
                    A(
                        "Compare 2 Offers",
                        href=f"/?tab=compare&sym={sym}",
                        cls=f"seg-item {'active' if tab == 'compare' else ''}",
                    ),
                    cls="segmented",
                ),
                A(
                    f"Currency: {sym}",
                    href=f"/?tab={tab}&sym={next_sym}",
                    cls="icon-pill-btn",
                ),
                Button(
                    svg_icon("moon", 15),
                    Span("Appearance"),
                    type="button",
                    onclick="toggleTheme()",
                    cls="icon-pill-btn",
                ),
                cls="toolbar-actions",
            ),
            cls="topbar",
        ),
        view,
        cls="app-shell",
    )


@rt("/calculate")
def post(
    principal: float = 1500000,
    annual_rate: float = 9.5,
    tenure_years: float = 10,
    moratorium_months: int = 0,
    moratorium_mode: str = "capitalize",
    partial_moratorium_amt: float = 2500,
    prepayment_amount: float = 0,
    prepayment_month: int = 18,
    reduce_tenure: str = "",
    annual_step_up_pct: float = 0,
    extra_emis_per_year: int = 0,
    tax_slab_pct: float = 20,
    processing_fee_pct: float = 1.0,
    sym: str = "₹",
):
    is_reduce_tenure = reduce_tenure == "true"
    data = calculate_loan_schedule(
        principal=principal,
        annual_rate=annual_rate,
        tenure_years=tenure_years,
        moratorium_months=moratorium_months,
        moratorium_mode=moratorium_mode,
        partial_moratorium_amt=partial_moratorium_amt,
        prepayment_amount=prepayment_amount,
        prepayment_month=prepayment_month,
        reduce_tenure=is_reduce_tenure,
        annual_step_up_pct=annual_step_up_pct,
        extra_emis_per_year=extra_emis_per_year,
        tax_slab_pct=tax_slab_pct,
        processing_fee_pct=processing_fee_pct,
    )
    qs = (
        f"principal={principal}&annual_rate={annual_rate}&tenure_years={tenure_years}"
        f"&moratorium_months={moratorium_months}&moratorium_mode={moratorium_mode}"
        f"&partial_moratorium_amt={partial_moratorium_amt}&prepayment_amount={prepayment_amount}"
        f"&prepayment_month={prepayment_month}&reduce_tenure={'true' if is_reduce_tenure else 'false'}"
        f"&annual_step_up_pct={annual_step_up_pct}&extra_emis_per_year={extra_emis_per_year}"
        f"&tax_slab_pct={tax_slab_pct}&processing_fee_pct={processing_fee_pct}&sym={sym}"
    )
    return render_results_panel(data, sym, qs)


@rt("/compare-calc")
def post(
    amt_a: float = 1500000,
    rate_a: float = 8.85,
    yrs_a: float = 10,
    mora_a: int = 12,
    fee_a: float = 0.5,
    amt_b: float = 1500000,
    rate_b: float = 10.40,
    yrs_b: float = 10,
    mora_b: int = 12,
    fee_b: float = 1.5,
    sym: str = "₹",
):
    return render_compare_results(amt_a, rate_a, yrs_a, mora_a, fee_a, amt_b, rate_b, yrs_b, mora_b, fee_b, sym)


@rt("/export-csv")
def get(
    principal: float = 1500000,
    annual_rate: float = 9.5,
    tenure_years: float = 10,
    moratorium_months: int = 12,
    moratorium_mode: str = "capitalize",
    partial_moratorium_amt: float = 2500,
    prepayment_amount: float = 100000,
    prepayment_month: int = 18,
    reduce_tenure: str = "true",
    annual_step_up_pct: float = 5,
    extra_emis_per_year: int = 0,
    tax_slab_pct: float = 20,
    processing_fee_pct: float = 1.0,
    sym: str = "₹",
):
    data = calculate_loan_schedule(
        principal=principal,
        annual_rate=annual_rate,
        tenure_years=tenure_years,
        moratorium_months=moratorium_months,
        moratorium_mode=moratorium_mode,
        partial_moratorium_amt=partial_moratorium_amt,
        prepayment_amount=prepayment_amount,
        prepayment_month=prepayment_month,
        reduce_tenure=(reduce_tenure == "true"),
        annual_step_up_pct=annual_step_up_pct,
        extra_emis_per_year=extra_emis_per_year,
        tax_slab_pct=tax_slab_pct,
        processing_fee_pct=processing_fee_pct,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Month", "Year", "Phase", "EMI Paid", "Principal", "Interest", "Prepayment", "Ending Balance"])
    for r in data["schedule"]:
        writer.writerow([r["month"], r["year"], r["phase"], r["emi"], r["principal"], r["interest"], r["prepayment"], r["balance"]])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=eduloan_amortization_schedule.csv"},
    )


if __name__ == "__main__":
    serve(port=5001)
