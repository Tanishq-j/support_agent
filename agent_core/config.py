"""Central place for every reversible default/judgment-call flag. See 00-MASTER-PLAN.md section 8 (D1-D15) for
the rationale behind each. Keep flags here, not scattered as magic literals through the codebase."""

BOUNDARY_INCLUSIVE = True   # D7: a refund exactly on day `refund_days` counts as in policy (docstring says
                            # "at most"), despite data/generate.py's own sample filter using strict "<".
