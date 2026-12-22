# ============================================================================
# Script:        PO_NOLINES_CHECK
# Language:      jython (python)
# Launch point:  Object Launch Point - PO - Save event (On Add, On Update)
# Vintage:       Maximo 7.5 / 7.6
# Purpose:       Block saving a PO that has no lines.
# ============================================================================

# NOTE (as-found): uses print for debugging, calls count() multiple times,
# and raises the error via the errorgroup/errorkey flags.

print "checking PO " + mbo.getString("ponum")

if mbo.getMboSet("POLINE").count() == 0:
    print "PO has no lines, current count = " + str(mbo.getMboSet("POLINE").count())
    errorgroup = "po"
    errorkey = "nolines"
