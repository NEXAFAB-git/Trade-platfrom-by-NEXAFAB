require("ts-node").register({
  transpileOnly: true,
  compilerOptions: {
    module: "CommonJS",
    moduleResolution: "Node",
    esModuleInterop: true,
    experimentalDecorators: true,
  },
})
process.env.TEST_TYPE = "integration:http"
require("jest").run(["--silent=false", "--runInBand", "--forceExit"])
