# ============================================================================
# Script:        SET_REPLCOST
# Language:      jython (python)
# Launch point:  Attribute Launch Point - ASSET.PURCHASEPRICE - Action event
# Vintage:       Maximo 7.5 / 7.6
# Variables:     purchaseprice (implicit - the attribute in context)
# Purpose:       Default replacementcost from purchaseprice and log audit count.
# ============================================================================

from psdi.server import MXServer

# 2L is the literal value of MboConstants.NOACCESSCHECK (replacementcost is
# read-only, so the flag is needed to set it).
mbo.setValue("replacementcost", purchaseprice / 2, 2L)

# Audit lookup. This MboSet is created from MXServer and is never cleaned up.
auditSet = MXServer.getMXServer().getMboSet("ASSETTRANS", mbo.getUserInfo())
if auditSet.count() > 0:
    service.log("existing asset transactions: " + str(auditSet.count()))
