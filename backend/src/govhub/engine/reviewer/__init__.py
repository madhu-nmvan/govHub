"""
The Reviewer flow — receiving, reviewing and deciding on a request for one
governance team.

Kept as its own package rather than folded into the submitter services
because the two have different shapes. The submitter flow is ONE graph run
per submission, checkpointed, with every derived field recomputed by `route`.
A review is not that: it is per-team state on an already-sealed package,
several teams acting in parallel, each with its own clock. Modelling it as
graph state would put five independent actors on one checkpoint and make
"who changed what" a merge problem.

So reviews live in ordinary tables, and the graph stays the submitter's.
The one place they meet is a clarification: raised here, answered through the
submitter's existing endpoint, and recorded against the sealed submission
as an addendum rather than a mutation of it.

Implements the REV-* stories in
`docs/Elevance GovHub User Stories-08112026.xlsx` (Reviewer tab) and the
clock rules in `SLA and Turnaround Reporting Proposal-08072026`.
"""
