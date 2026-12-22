# ============================================================================
# Script:        CALC   (Library script - no launch point)
# Language:      jython (python)
# Vintage:       Maximo 7.6 (Map-based library pattern)
# Purpose:       Multiply two values passed in via the context Map.
# ============================================================================

# NOTE (as-found): a single-purpose library script. Inputs a and b arrive as
# context variables; the result is written back to r. To add another utility
# you'd have to create a whole new library script.

r = a * b
