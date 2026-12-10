# Subject Country routes an Offering Request to a country specialist

GLS CX Internal - APAC Bangalore is a mixed Assignment Group: an Offering Request round-robins to whoever is on the Bangalore shift, so a China request can land on any Bangalore agent and can never reach the Greater China specialist (who is not in that pool at all). We route Offering Requests by the **Subject Country** — the country named in the short description, a different signal from LMS Country — to the country's specialist: a fixed person, not an On-Shift Pool, assigned in place when she is on Shift.

## Considered Options

- **Assign regardless of Shift:** rejected. A request sitting in one person's queue overnight or over PTO has no visibility in the shared queue; waiting unassigned until her Shift opens is no worse for handling and visible to everyone.
- **Fall back to the mixed On-Shift Pool when she is off Shift:** rejected. The whole point is ownership — a random Bangalore agent cannot action another country's subject-line offering.
- **Route to the country Sub-region's pool (`japan`/`gcg`/`kr`):** rejected. Pools do not guarantee the specific person: the `kr` pool also contains the Japan specialist, and pools gain and lose members.
- **Move the Ticket to the country Assignment Group (Türkiye-style):** rejected. Changes queue reporting and hands dispatch to the destination queue's pool, which again does not guarantee the person. Precedent shows in-place assignment to a non-member works (RHT0029559).
- **Reuse the `countries` config key (LMS Country machinery):** rejected. The mixed-group detection would silently activate LMS Country routing on the Bangalore queue — routing learner emails by sender country, a behavior nobody asked for. Subject Country and LMS Country must stay separate signals.
- **Check the specialist's on-Shift status via one of her existing groups:** rejected. Couples the gate to group membership that can drift, and keeps two config facts in sync.
- **Dedicated one-person schedule blocks (chosen):** `offering-japan`, `offering-greater-china`, `offering-korea` share the Bangalore Assignment Group sys_id exactly like `audit-apac`. The engine peeks the block: on Shift → assign that person in place; off Shift, on PTO (PTO deactivates schedules), or block missing → the Ticket stays unassigned, no fallback. Subject matching is tolerant — containment of "offering creation request" plus a whole-subject country token scan — because real subjects vary ("CN Offering Creation Request Sheet", "Offering Creation Request: Taiwan").

## Consequences

- New `subject_country_routing` key on the `gls-cx-int-apac-blr` group in `SNOW_GROUPS_CONFIG` (routes: country aliases → schedule block). `offering-` joins `audit-`/`rhls-entitlement-`/`tua-` as a schedule-only slug prefix. Country and person changes are config-only.
- The check runs after TUA and before Email Alias. The run-loop's nobody-on-Shift gate must let Offering Requests through even when the Bangalore pool is empty — they peek their own block.
- Assigned in place: the ticket keeps the Bangalore Assignment Group; the specialist need not be a member. A failed assign PATCH leaves the Ticket unassigned (fail-closed).
- No `commit_shift` on this path — ownership routing is outside Round-Robin and consumes no turn.
- The standard customer ACK is sent; the LMS lookup work note is skipped; a routing work note is added instead.
- An unmapped or missing Subject Country stays on the mixed On-Shift Pool (today's behavior).
- If CX later adds a second person to an offering block it becomes a two-person pool automatically — no code change.
