# ============================================================================
# Script:        SPAREPART_QTY_INIT
# Language:      jython (python)
# Launch point:  Object Launch Point - ASSET - Initialize event
# Vintage:       Maximo 7.5 (predates the Attribute "Init Value" launch point)
# Variables:     sptqt (OUT       -> sparepartqty)            # non-persistent
#                qtys  (IN, array -> sparepart.quantity*)
# Purpose:       Show the total spare-part quantity as a calculated field.
# ============================================================================

# NOTE (as-found): this runs on EVERY Asset MBO that gets initialized - including
# every row loaded into the List tab and every Asset pulled by the API / MIF /
# escalations - even when sparepartqty is never displayed or used.

if qtys is not None:
    sptqt = sum(qtys)

sptqt_readonly = True
