require("ts-node/register")
process.env.TEST_TYPE = "integration:http"
require("jest").run(["--silent=false", "--runInBand", "--forceExit"])
