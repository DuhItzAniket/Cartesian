"""Goal-conditioned prover for equations about recursive functions on Nat, Bool, List Nat and binary trees.

Search runs on a first-order copy of the Lean goal. A theorem counts as solved only after a complete Lean script,
rendered from the search result, has been accepted by Lean.
"""
