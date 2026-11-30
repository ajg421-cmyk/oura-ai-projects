# 📈 Oura Lifecycle Strategy

**A marketing strategy that ranks customers by how much they wear the ring, not what they spent.**

**Slides:** [view online](https://ajg421-cmyk.github.io/oura-ai-projects/marketing-strategy/slides/) · [PDF](slides/oura-lifecycle-strategy.pdf)

## The problem with standard RFM

RFM (recency, frequency, monetary) usually scores customers on purchases. That breaks for Oura: you buy the ring once, and the membership bills automatically. Purchase-based scoring would rank almost everyone the same.

## What I did instead

I rebuilt RFM around behavior:

| | Measures | Why |
|---|---|---|
| **Recency** | days since the ring last synced | shows whether they're still wearing it |
| **Frequency** | weeks worn 4+ nights, out of the last 12 | habit, not one good week |
| **Monetary** | paid membership months | the recurring relationship, not the one-time ring purchase |

Customers fall into value tiers, from **Anchors** to **Never-Habit Lapsed**, with membership status applied first.

## The three calls

1. **Score behavior, not purchases.** Wear and paid tenure decide value.
2. **Win the first year.** Year-One Members get the most investment, because that's where churn concentrates.
3. **Let the drawer rings go.** Never-Habit Lapsed customers get one survey, then no more marketing.

## The plays

A triggered email for each lifecycle stage, each with a trigger, goal, subject line, call to action and what *not* to do:

**Acquire** (sizing kit shipped) → **Onboard** (day 23) → **Grow** (60 days paid) → **Retain** (month 9) → **Win Back** (7 days after cancelling)

The deck closes with a point of view on where the CRM budget should go.

*Tiers and thresholds are my own assumptions, applied to a hypothetical 24-customer file. Student project; not affiliated with Oura.*
