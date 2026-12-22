# ============================================================================
# Script:        PO_TOTALS
# Language:      jython (python)
# Launch point:  Object Launch Point - PO - Save event (Before Save)
# Vintage:       Maximo 7.6
# Purpose:       Calls the CALC library script to compute a custom total.
# ============================================================================

# NOTE (as-found): invokes the CALC library script the old way - build a java
# HashMap, push it in, read the result back out of the same map.

from java.util import HashMap

map = HashMap()
map.put("a", 2)
map.put("b", 3)
service.invokeScript("CALC", map)
res = map.get("r")

mbo.setValue("CUSTOMTOTAL", res)
