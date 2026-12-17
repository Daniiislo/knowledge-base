function fallback() { return 1; }
function startup() { fallback(); return require("./service.js"); }
module.exports = startup;
