# Who this is for, and what each signal means

## Target customer
Small and mid-sized companies, mostly in Europe, that are starting or maintaining security
compliance (ISO 27001, TISAX, SOC 2, NIS2) and would buy software to help. A company that
*sells* compliance help (software, consulting, audits) is not a buyer, and scores 0.

## Signals (keyword rules v1, English and German, frozen)
| Signal | Points | What it is | Why it matters (my reasoning, not measured) |
|---|---|---|---|
| iso27001 | 30 | "27001" in a post | a named standard suggests a project or an existing programme |
| tisax | 30 | "TISAX" in a post | automotive supply chain requirement, a hard customer demand |
| soc2 | 25 | "SOC 2" | usually driven by enterprise customers asking for a report |
| security_role | 25 | a security title (CISO, Informationssicherheitsbeauftragter, Security Engineer...) in the post TITLE only | someone is being hired to own security |
| isms | 20 | "ISMS" | an information security management system is being run or built |
| nis2 | 15 | "NIS2" | EU regulation: a deadline, but a weaker buying signal |
| certification | 10 | "Zertifizierung" or "certified" within a few words of an ISO 27xxx, TISAX, SOC 2 or infosec term | a bare "certification" is far too generic, so it only counts next to a security topic |

Plus up to +10 for recency (fades over 30 days), +15 for 20 to 500 employees (-10 over 1,000),
+10 for a DACH location and +5 for the rest of the EU. Each signal type counts once per account.
The score is capped at 100 and every point is stored with its reason.

## What the labelled data says about each rule
400 hand-labelled posts from one snapshot (see `ml-experiments.md`). Posts can match several
rules, so the rows overlap.

| Rule | Flagged posts | Strong | Strong or maybe |
|---|---|---|---|
| soc2 | 13 | 9 | 13 |
| iso27001 | 29 | 13 | 22 |
| certification | 9 | 4 | 5 |
| isms | 4 | 2 | 2 |
| security_role | 17 | 1 | 15 |
| nis2 | 5 | 0 | 2 |

- SOC 2 is the cleanest signal. `security_role` is a good "maybe" detector but almost never
  marks a strong one. NIS2 produced no strong posts.
- **TISAX never appeared in the snapshot**, so that rule is tested only by unit tests.
- Seven of the 41 flagged posts were vendors; the blocklist handles them, but four of its
  entries came from reading the gold labels, so it is not a fair test of generalisation.

## Known gaps
- `employee_count` is never filled (the job boards do not give it), so the size rules never
  fire. Country is guessed from the location text, so the DACH points do fire.
- An "industry fit" rule from the original plan (automotive for TISAX, SaaS for SOC 2) was not built.
- A role with no named standard (IAM, device management, SOC lead, IT audit) is invisible to the rules.
  Eight such posts were labelled "maybe" among the unflagged ones.
- Alerts go to a rep for scores of 60 or more, and again only when the score rises by 10.
