# ============================================================================
# Script:        ASSETNUM_VALIDATION
# Language:      jython (python)
# Launch point:  Object Launch Point - ASSET - Save event (On Add)
# Vintage:       Maximo 7.5 era
# Variables:     anum  (IN  -> assetnum)
#                atype (IN  -> assettype)   # bound to the DISPLAY value
# Purpose:       Enforce an assetnum prefix based on the asset type.
# ============================================================================

# NOTE (as-found): errors are raised by setting the errorgroup/errorkey/params
# implicit variables. The script keeps running after these are set.

if atype == 'FACILITIES' and not anum.startswith('FT'):
    errorgroup = 'asset'
    errorkey = 'invalidassetprefix'
    params = ['FT']
elif atype == 'FLEET' and not anum.startswith('FL'):
    errorgroup = 'asset'
    errorkey = 'invalidassetprefix'
    params = ['FL']
elif atype == 'IT' and not anum.startswith('IT'):
    errorgroup = 'asset'
    errorkey = 'invalidassetprefix'
    params = ['IT']
