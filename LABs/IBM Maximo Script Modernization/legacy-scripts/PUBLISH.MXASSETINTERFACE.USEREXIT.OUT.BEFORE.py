# ============================================================================
# Script:        PUBLISH.MXASSETINTERFACE.USEREXIT.OUT.BEFORE
# Language:      jython (python)
# Type:          Publish Channel - User Exit (before external exit)
# Channel:       MXASSETINTERFACE
# Vintage:       Maximo 7.6
# Purpose:       Do not publish asset events when the asset is BROKEN.
# ============================================================================

# NOTE (as-found): the skip happens at the user-exit stage - which runs AFTER
# the MBO has already been serialized into the outbound message. The work to
# build the message is wasted whenever the event is skipped.

if irData.getCurrentData("STATUS") == "BROKEN":
    service.raiseSkipTransaction()
