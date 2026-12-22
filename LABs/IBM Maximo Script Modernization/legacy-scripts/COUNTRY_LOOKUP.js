// ============================================================================
// Script:        COUNTRY_LOOKUP
// Language:      javascript  (Rhino-era - relies on the Mozilla compatibility
//                             script when running under Nashorn)
// Launch point:  Attribute Launch Point - ADDRESS.ADDRESS5 - Retrieve List
// Vintage:       Maximo 7.5 / 7.6
// Purpose:       Build a country lookup list from an external REST service.
// ============================================================================

// NOTE (as-found): uses importPackage (Rhino / Mozilla-compat) and eval() to
// parse JSON. Loading the Mozilla compatibility shim under Nashorn (Java 8)
// hurts performance.

importPackage(java.util);
importPackage(Packages.psdi.server);

var jsonResp = service.httpget("http://api.example.com/countries", "user", "pass");
var countries = eval('(' + jsonResp + ')');

var countriesSet = MXServer.getMXServer().getMboSet("COUNTRY", userInfo);
for (var c in countries) {
    var m = countriesSet.add();
    m.setValue("name", c);
    m.setValue("description", countries[c]);
}

listMboSet = countriesSet;
srcKeys = ["NAME"];
targetKeys = ["ADDRESS5"];
