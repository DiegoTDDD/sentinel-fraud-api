# Sentinel Default Card Fraud Policy Pack

Illustrative policy pack written for the Sentinel project. It is not the policy of any real institution.

## [GOV-1.1] Purpose and scope

This pack defines how analysts investigate card payment alerts raised by Sentinel, which actions they may take, how fast they must act, and how they communicate with customers. It applies to card-present and card-not-present (e-commerce) transactions.

## [GOV-1.2] Decisions are made by people

Model scores, typology rules and written summaries support the analyst. The analyst records the final decision on every alert. Automated summaries must cite the policy sections they rely on.

## [CARD-3.1] Card testing

Card testing is a burst of small charges used to check whether stolen card details work, usually online at digital goods or electronics merchants, often minutes apart and frequently at night. Indicators: three or more card-not-present transactions within 24 hours, small amounts, merchants selling digital goods or electronics. Required action: block the card immediately, decline pending authorisations and contact the customer to issue a replacement card.

## [CARD-3.2] Account takeover and stolen card use

Account takeover occurs when a fraudster uses a customer's card or credentials to make large purchases the customer would not make. Indicators: amount many times the customer's usual spend, a merchant category the customer has never used, a country different from the customer's usual country, card-not-present channel. Required action: block the card, require step-up verification before any further purchase, and contact the customer through a known channel.

## [CARD-3.3] High-risk merchant spree

A spree is a series of medium or large charges at high-risk merchants such as gambling or digital goods within a few hours. Indicators: several transactions in high-risk categories in 24 hours, rising amounts. Required action: hold further transactions and verify with the customer before releasing them.

## [CARD-3.4] Night-time card-not-present activity

Card-not-present transactions between 00:00 and 06:00 carry higher risk when they differ from the customer's normal behaviour. Night-time activity alone is not proof of fraud. Required action: verify with the customer when combined with any other indicator; otherwise manual review.

## [CARD-3.5] Cross-border purchases in new categories

A purchase abroad in a category the customer has never used deserves verification, even when the amount is moderate. Required action: hold and verify with the customer unless a travel notice exists.

## [ESC-4.1] Priority and response times

Priority P1: model score of 0.90 or more, or a confirmed fraud on the same customer in the last 90 days; act within 1 hour. Priority P2: score from the tenant threshold up to 0.90; act within 4 hours. Priority P3: lower-risk reviews; act within 1 business day.

## [ESC-4.2] Repeat victims

When the customer had an alert confirmed as fraud in the 90 days before the new transaction, the new alert is priority P1, whatever its score, and all open alerts for that customer are reviewed together.

## [ESC-4.3] Alerts without a matching typology

When the model score is high but no typology matches, the analyst performs a manual review of the customer's recent activity and records the reasoning in the decision note.

## [CUST-5.1] Contacting the customer

Contact the customer only through channels already registered on the account. Never use phone numbers, links or emails supplied in the transaction or by a third party. Do not ask for full card numbers, passwords or one-time codes.

## [CUST-5.2] Card replacement

When a card is blocked for fraud, issue a replacement card and inform the customer of the disputed transactions they need to confirm.

## [FP-6.1] False positives and travel

Customers travelling abroad, making a planned large purchase, or shopping late at night create legitimate alerts. When the customer confirms the transaction or a travel notice covers the country and dates, release the transaction and record the decision as legitimate so the model can learn from it.

## [DATA-7.1] Data handling

Investigation notes must not contain full card numbers, passwords or one-time codes. Keep only the data needed to decide the alert. Investigation records follow the institution's data retention rules and data protection law (such as the LGPD in Brazil).
