# <Module Name> — Memory Log

> Dated, append-only running log. This is what makes re-verification (`RULES.md` §1) fast instead of a full re-audit every time someone picks this module back up — including an agent with no memory of previous sessions. Newest entry at the top. Never delete an entry; if something turned out to be wrong, add a new entry correcting it and say so.

---

### <YYYY-MM-DD> — <short title, e.g. "Initial deep audit">

**Who/what:** <developer name, or "agent deep-audit pass">

**What was checked:**
<what code was read, what was verified against what>

**What was found:**
<findings — especially anything that corrected a previous assumption>

**Decisions made:**
<any design/scope decisions made in this session, with the reasoning — this is what future-you needs, not just the conclusion>

**Next steps / open questions:**
<what's left, what needs a business-side answer before proceeding, what to check next time>

---
