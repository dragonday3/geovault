# Privacy impact assessment: GeoVault

| | |
|---|---|
| **System** | GeoVault: a map of public places plus private saved places ("boxes") that can be shared at reduced precision. Melbourne (AU), Bengaluru and Ahmedabad (IN). |
| **Version assessed** | `main` at milestone P3-2 (2026-11-29), local deployment; the planned AWS ap-south-1 deployment (geovault-infra C4) is in scope where noted |
| **Method** | The OAIC *Guide to undertaking privacy impact assessments* (describe, map flows, analyse against the APPs, manage risks, recommend, respond). It is extended with the obligations of India's DPDP Act 2023 and DPDP Rules 2025. |
| **Inputs** | [pi-inventory.md](pi-inventory.md) (what is held and where), [threat-model.md](../threat-model.md), [location-precision.md](location-precision.md), [photo-handling.md](photo-handling.md), [retention.md](retention.md) |
| **Status** | Self-assessment by the developer for a portfolio project. **Not legal advice.** Statements of law are paraphrased and cite their sources; a real launch needs review by a qualified lawyer in each jurisdiction. |

## 1. Executive summary

GeoVault's design is already privacy-protective:
- exact locations reach only their owner, and everyone else gets a grid-snapped point computed
  in SQL;
- photos are rebuilt without metadata;
- there are no third-party scripts, analytics or advertising;
- users can export their data and delete their account;
- a retention job erases what is no longer needed.

The assessment found **one compliance defect that has already been fixed**, and **eight
actions**. P3-2b completed the user-facing ones (A1, A2, A3, A5, and A7 in part). Most of them concern the *legal paperwork around* the system (notice, consent,
children, complaints), not its security.

| # | Finding | Rating | Status |
|---|---|---|---|
| F1 | P3-1 nulled audit IP addresses after 180 days (the CERT-In minimum). DPDP Rules r.6(1)(e) and r.8(3) require logs and the associated personal data for **one year**. | High (compliance) | **Fixed in this milestone:** floor raised to 365 days in code, with tests and a mutation check |
| F2 | There is **no privacy policy or collection notice**: APP 1, APP 5, DPDP s.5 and r.3 | High | **Done (P3-2b):** `#/privacy` notice, linked from registration and the Hall |
| F3 | There is **no recorded consent** tied to a notice version: DPDP s.6 | High (IN) | **Done (P3-2b):** explicit consent required and stored with notice version and time; re-consent when the notice changes |
| F4 | There is **no age gate**: DPDP s.9 requires verifiable parental consent for anyone under 18; Australia's Children's Online Privacy Code is coming | Medium | **Done (P3-2b):** 18+ declaration required and recorded |
| F5 | **DPDP r.8(3)** requires processing data and logs to be kept for at least a year, even after the purpose ends. Account deletion erases identity immediately. | Medium (interpretation) | Open: A4 |
| F6 | **No published contact point or grievance process**: APP 1.4(e), DPDP s.8(9)–(10), s.13 | Medium | **Done in the product (P3-2b):** the notice shows the configured contact (`GEOVAULT_PRIVACY_CONTACT`), a 30-day response target, and the OAIC and Data Protection Board as escalation routes. Operationally open until a real contact exists at deployment. |
| F7 | **No breach response plan** yet: the NDB scheme, DPDP r.7 (72 hours) and CERT-In (6 hours) | Medium | **Done (P3-3):** [breach-response.md](breach-response.md), with containment tooling and Drill 1 |
| F8 | **Map tiles** disclose the viewed area and IP address to OpenStreetMap; free-text labels are shared as written | Low | **Partly done (P3-2b):** both are disclosed in the notice, and the label field warns that it is shown as written. A tile proxy is still open. |
| F9 | **Processor terms** (AWS) and **log location** must be settled before deployment | Low now (not deployed) | Open: A8, at C4 |

## 2. Applicability

| Law | Applies? | Reasoning |
|---|---|---|
| **Privacy Act 1988 (Cth)** and the APPs | **Probably not as a legal obligation; adopted as the standard** | The APPs bind "APP entities". Most businesses with annual turnover of A$3 million or less are exempt (the *small business exemption*, s.6D), and an individual's portfolio project falls below it. Reform proposals would remove the exemption. GeoVault therefore assesses itself against all 13 APPs as if it were covered, which is also what a real operator in Melbourne would need. |
| Privacy and Other Legislation Amendment Act 2024 | Context | It added a **statutory tort** for serious invasions of privacy (commenced 10 June 2025). This applies to individuals and organisations regardless of size, and misuse of someone's location is a textbook scenario. From **10 December 2026**, APP 1 privacy policies must describe **automated decisions** that significantly affect individuals; GeoVault makes none. A **Children's Online Privacy Code** is being developed by the OAIC. |
| **DPDP Act 2023** (India) | **Yes**, once its operative provisions commence | It applies to digital personal data processed in India, and to processing outside India in connection with offering goods or services to people in India. GeoVault serves Bengaluru and Ahmedabad, and the planned deployment is in Mumbai. The operator is the **Data Fiduciary**. GeoVault is not a Significant Data Fiduciary (no notification, small scale). |
| **DPDP Rules 2025** | **Yes, in phases** | Notified on 13 November 2025. Rule 1: rules 1, 2 and 17–21 (the Board) commenced on publication; rule 4 (consent managers) one year later; **rules 3 and 5–16 (notice, security, breach, retention, children, rights) 18 months after publication, around May 2027.** GeoVault prepares for the full set now. |
| **CERT-In Directions** (28 April 2022, under IT Act s.70B) | Yes, for the deployed service in India | Report specified cyber incidents to CERT-In **within 6 hours**; keep ICT system logs for a **rolling 180 days within India**; synchronise clocks to NTP. |

## 3. Description and information flows

GeoVault is described in [../project-guide.md](../project-guide.md). Every personal
information element (email, display name, exact saved locations, notes, photos, shares,
sessions, audit events, IP addresses) is listed with its purpose, visibility and retention in
[pi-inventory.md](pi-inventory.md) §1, and the flows are mapped in §2.

Three properties matter most for this assessment:

1. **Location is the core data and is treated as high sensitivity.** A saved place can reveal a
   home, workplace or routine. Saving "my mosque" or "my clinic" can reveal **sensitive
   information** in the Privacy Act's sense (religion, health) even though the app never asks
   for it.
2. **Non-owners never receive exact locations.** Cloaking happens inside the database, and the
   response types for non-owners cannot hold them.
3. **Nothing is sold, profiled, advertised or sent to analytics.** The only third parties a
   browser contacts are the OSM tile servers, and Bhuvan when the user chooses to open it.

## 4. Analysis against the Australian Privacy Principles

Ratings show the residual privacy risk after existing controls: **L**ow, **M**edium or **H**igh.

| APP | Requirement (paraphrased) | How GeoVault meets it | Gap | Risk |
|---|---|---|---|---|
| **1** Open and transparent management | Practices, procedures and systems to comply with the APPs; a clear, up-to-date **privacy policy** covering what is collected, why, access and correction, complaints and overseas disclosure | Privacy by design (this PIA, the threat model, retention, tests). Docs are public on GitHub. | **No user-facing privacy policy**, and no complaints process (F2, F6) | **H** → A1, A5 |
| **2** Anonymity and pseudonymity | Let people deal anonymously or with a pseudonym where practicable | The public map works with no account. The display name is free text, so a pseudonym works. Recipients see only the display name. An email is needed for an account (login and recovery). | None | L |
| **3** Collection of solicited information | Collect only what is reasonably necessary; sensitive information only with consent; by lawful and fair means | Minimal fields: email, password, display name. Content is user-supplied. IP and user agent are kept for security only. Photo metadata is discarded, not collected. | Sensitive information *can* be volunteered through labels, notes or photos, with no consent wording (F2, F3) | M → A1, A2 |
| **4** Unsolicited information | Deal with unsolicited PI; destroy it if it could not have been collected | — | Photos or notes may include **other people** (faces, names). There are users' own deletion tools, but no reporting route. | L → A5 |
| **5** Notification of collection | At or before collection, tell people who is collecting, why, consequences, disclosures, overseas recipients, and how to access or complain | — | **No collection notice at registration or on upload** | **H** → A1 |
| **6** Use or disclosure | Use or disclose only for the primary purpose or a permitted secondary one | Data is used only to run the features the user invokes. Sharing is **user-directed**, cloaked, revocable and expiring. GeoServer publishes only the public-places view (DB role enforced). No disclosure to third parties. | None | L |
| **7** Direct marketing | Conditions and opt-out | No marketing. No email is sent at all. | None (N/A) | L |
| **8** Cross-border disclosure | Take reasonable steps before disclosing PI overseas; the entity stays accountable | Locally hosted. The planned deployment keeps **Australian users' data in Mumbai**. Storing data on infrastructure the operator controls is generally treated as a *use*, not a *disclosure*, but the privacy policy must still say where data is held. | Overseas location not disclosed (F2) | M → A1 |
| **9** Government identifiers | Don't adopt or use them | None collected | None | L |
| **10** Quality | Accurate, up to date and complete | User-maintained. No inference or enrichment. | Emails are not verified (minor) | L |
| **11** Security; destroy or de-identify | Reasonable steps to protect; destroy when no longer needed | Strong and tested: Argon2id, rotating hashed tokens, owner-only queries (BOLA tests), CSP, metadata stripping, redacted logs, a least-privilege DB role, CI scanning, a STRIDE threat model, and the **retention job** (P3-1). Deletion erases content at once. | Audit log can be deleted by the app role; deployed log shipping is pending (C4) | L → A8 |
| **12** Access | Give access on request | **Export my data** (JSON, everything held) | Self-service only, with no documented response route for requests outside the app | L → A5 |
| **13** Correction | Correct inaccurate PI on request | Users edit their name, labels and notes, and can delete anything | Same as APP 12 | L → A5 |

## 5. Analysis against the DPDP Act 2023 and DPDP Rules 2025

| Obligation | Source | In force | GeoVault today | Gap / action |
|---|---|---|---|---|
| Lawful ground: **consent** or a "legitimate use" | Act s.4, s.6, s.7 | Act provisions as notified; the operative duties align with the Rules phase | Users act voluntarily, but consent is not captured | **A2:** an explicit consent step at registration, recording notice version and time |
| **Notice** before or with the consent request: itemised data, purposes, how to withdraw or exercise rights, how to complain to the Board; plain, standalone, in English or a language in the Eighth Schedule | s.5; r.3 | ~May 2027 | None | **A1:** a notice page, linked from registration |
| Consent **as easy to withdraw** as to give | s.6(4) | as above | Account deletion and making places private stop all processing and sharing | Document it in the notice (A1) |
| **Accuracy** where data affects decisions or is disclosed | s.8(3) | as above | User-maintained | — |
| **Reasonable security safeguards**: encryption, obfuscation or masking; access control; logs and monitoring; backups; **logs and personal data kept 1 year**; processor contract terms | s.8(5); r.6 | ~May 2027 | Strong controls (see APP 11). Logs: **fixed to 365 days (F1)**. Backups: not configured locally. | **A8:** at deployment, settle backups (encrypted, retention-aligned) and processor terms (AWS Data Processing Addendum) |
| **Breach intimation**: each affected Data Principal *without delay*; the Board *without delay*, then a detailed report **within 72 hours** | s.8(6); r.7 | ~May 2027 | No plan | **A6:** milestone P3-3 |
| **Erasure** when the purpose is no longer served or consent is withdrawn, unless law requires retention | s.8(7); r.8(1)–(2) (time-based erasure applies to Third Schedule classes) | ~May 2027 | Immediate erasure on account or content deletion; retention job | GeoVault is not a Third Schedule class, so no forced inactivity deletion |
| Keep processing data, **traffic data and logs for at least 1 year**, then erase | r.8(3) | ~May 2027 | Audit events are kept 400 days and IPs 365 days. **Identity is anonymised immediately on account deletion.** | **A4:** see §6.2 |
| **Contact** of a person who can answer questions about processing; a **grievance redressal** mechanism | s.8(9), s.8(10), s.13; r.9 | ~May 2027 | None | **A5** |
| **Children (under 18)**: verifiable parental consent; no tracking, behavioural monitoring or targeted advertising | s.9; r.10 | ~May 2027 | No age check | **A3:** 18+ only, declared at registration. GeoVault does no tracking or advertising in any case. |
| **Rights**: access summary (s.11), correction and erasure (s.12), grievance (s.13), nominate (s.14) | s.11–14; r.14 | ~May 2027 | Export, edit, delete exist; no nomination or grievance route | A5: document the request route and response times |
| **Cross-border transfer**: allowed except to countries the Government restricts | s.16; r.15 | ~May 2027 | Indian users' data stays in India (ap-south-1) | None |
| Duties of a **Significant Data Fiduciary** (DPO, audits, DPIA) | s.10; r.13 | — | Not an SDF | None. This PIA is voluntary good practice. |

## 5a. APP and DPDP side by side: the differences that shape the design

| Topic | Australia (Privacy Act / APPs) | India (DPDP Act / Rules) | What GeoVault does |
|---|---|---|---|
| Who is covered | APP entities. Most businesses at or under A$3M turnover are exempt (s.6D). | Any Data Fiduciary processing digital personal data, with no size exemption. Personal or domestic use is excluded. | Meets both as if covered |
| Basis for processing | Not consent-centric: collection must be reasonably necessary, and *sensitive* information needs consent | **Consent** (notice-based, specific, withdrawable) or a listed "legitimate use" | Explicit consent at registration (A2) satisfies both |
| Special categories | "Sensitive information" (health, religion and others) has stricter rules | No special category, but **children's** data has its own rules | Treats location as high sensitivity, and limits the service to adults (A3) |
| Children | Children's Online Privacy Code in development (2024 amendments) | **Under 18**: verifiable parental consent; no tracking or targeted ads | 18+ declaration (A3) |
| Breach notification | Only an **eligible** breach (likely to cause serious harm). Assess within 30 days, then notify the OAIC and individuals as soon as practicable. | **Every** personal data breach: individuals and the Board without delay; detailed report to the Board within **72 hours** | Plan follows the stricter Indian clock (P3-3) |
| Security logs | Reasonable steps (APP 11) | Logs and associated personal data for **1 year** (r.6(1)(e), r.8(3)), plus CERT-In: 180 days in India | 365 days in code (F1) |
| Cross-border | APP 8: the entity stays accountable for overseas recipients | Allowed unless the Government restricts a country (s.16) | Indian data stays in India; overseas storage of AU data is disclosed (A1) |
| Individual remedies | OAIC complaints; **statutory tort** for serious invasions of privacy (since 10 June 2025) | Grievance to the Data Fiduciary, then the Data Protection Board; no private damages action | Contact and grievance route (A5) |
| Maximum penalties | Serious or repeated interference: up to the greatest of A$50M, 3× the benefit, or 30 % of adjusted turnover | Up to ₹250 crore (failing to take reasonable security safeguards); up to ₹200 crore (breach notification, children) | — |
| Regulator | OAIC | Data Protection Board of India | — |

## 6. Key risks and analysis

### 6.1 Location re-identification through shared views (residual)

Cloaked points still reveal a grid cell. Several shares, or the same place shared at different
precisions, narrow it down. The **statutory tort** (AU) raises the stakes of a design that
leaks a home location. Existing mitigations:
- deterministic snapping, so repeated requests cannot be averaged towards the truth;
- no linked place or note in shared views;
- private places disable every share at once.

**Quantified in P3-5** ([reidentification.md](reidentification.md)):
- the deterministic grid resists averaging;
- fresh noise does not (homes recovered to within 4–49 m);
- 500 m roughly halves to quarters home re-identification compared with 100 m, while keeping
  80 % "nearby" utility. The default precision moved to 500 m.

The remaining exposure is auxiliary knowledge: one recipient given both your home and your
workplace (risk R-26). Rating: **M**. Since 2026-12-03 the owner is warned when one person
already holds keys to their other boxes, with a one-click revoke.

### 6.2 DPDP r.8(3) versus immediate erasure (interpretation)

Rule 8(3) requires a Data Fiduciary to keep "personal data, associated traffic data and other
logs of the processing" for at least one year, for the Seventh Schedule purposes (essentially
lawful requests from the State). GeoVault erases places, notes and photos immediately on
deletion, and anonymises the account's identity. **It keeps** the audit events, with the IP
address and user agent, for the full year.

How much *content* r.8(3) requires to be kept is a question of interpretation. Location
content is exactly the data a user deleting their account expects to be gone.

**Recommendation (A4):** keep the current approach (events and network identifiers for one
year, content erased), and add a **restricted, encrypted "deletion record"**. It would hold the
erased account's email and the deletion time for one year, readable only by the operator for a
lawful request, and then be purged by the retention job. Take legal advice before May 2027 on
whether content must also be retained.

### 6.3 Missing notice and consent (F2, F3)

This is the largest gap, and it is cheap to fix. Without a notice, users of a location app
cannot know about cloaking, the OSM disclosure, retention periods, overseas storage or how to
complain. **A1 and A2 should be done before any public deployment.**

### 6.4 Children (F4)

A location app that can reveal a child's home or school is high-harm, even though GeoVault
does no profiling. **A3** limits the service to adults (18+, declared). Verifiable parental
consent is not proportionate for a portfolio project. Rating: **M**, falling to **L** after A3.

## 7. Action plan

| # | Action | Addresses | Owner | When |
|---|---|---|---|---|
| A1 | Publish a **privacy notice** (one document meeting APP 1/5 and DPDP s.5/r.3): data items, purposes, cloaking, retention table, OSM and Bhuvan, storage location (local; ap-south-1 when deployed), rights, how to withdraw, contact, complaints (OAIC; Data Protection Board). Link it from the footer and the registration form. | F2, F8 (part) | Developer | Next milestone (P3-2b) |
| A2 | **Consent at registration**: an unticked checkbox ("I have read the privacy notice"); store `notice_version` and `consented_at`; re-prompt when the notice changes | F3 | Developer | P3-2b |
| A3 | **18+ declaration** at registration; state in the notice that the service is not for children | F4 | Developer | P3-2b |
| A4 | **Deletion record** for r.8(3) (encrypted, 1 year, operator-only); legal advice on content retention | F5 | Developer + lawyer | Before May 2027 |
| A5 | **Contact and grievance route**: a contact address in the notice; response targets (30 days AU; within the period the Rules prescribe for IN); a reporting route for third-party content | F6 | Developer | P3-2b (text); operational at deployment |
| A6 | **Breach response plan** covering NDB (assess within 30 days, notify the OAIC and individuals), DPDP r.7 (without delay, and 72 hours to the Board) and CERT-In (6 hours) | F7 | Developer | **P3-3** |
| A7 | Note the OSM tile disclosure in the notice. Consider proxying or self-hosting tiles. Warn in the UI that labels are shown as written to people you share with. | F8 | Developer | P3-2b (notice and UI warning); proxy later |
| A8 | At deployment: AWS data processing terms; backups encrypted and within the retention policy; logs shipped off-host for 1 year in ap-south-1 | F9, APP 11 | Developer | **C4** |

## 8. Sources

- Privacy Act 1988 (Cth), Schedule 1: Australian Privacy Principles; s.6D (small business).
- OAIC, *Guide to undertaking privacy impact assessments*; *Australian Privacy Principles guidelines*.
- Privacy and Other Legislation Amendment Act 2024 (Cth),
  [Federal Register of Legislation C2024A00128](https://www.legislation.gov.au/C2024A00128/asmade).
  Statutory tort commenced 10 June 2025 and the ADM transparency obligation applies from
  10 December 2026 ([Corrs, 17 June 2025](https://www.corrs.com.au/insights/australias-ongoing-privacy-reforms-bolstering-australias-privacy-regulatory-framework)).
- Digital Personal Data Protection Act, 2023 (India).
- Digital Personal Data Protection Rules, 2025, notified 13 November 2025. Rule text for rules
  1, 6, 7 and 8 was checked on 2026-11-29 against the reproduction at
  [dpdpa.com](https://dpdpa.com/dpdparules/rule6.html); confirm against the
  [MeitY](https://www.meity.gov.in/) Gazette copy before relying on it. Commencement summaries:
  [AZB & Partners](https://www.azbpartners.com/bank/indias-digital-personal-data-protection-act-phased-rollout-and-key-compliance-milestones/),
  [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/).
- CERT-In Directions under s.70B(6) of the IT Act, 2000, dated 28 April 2022.
