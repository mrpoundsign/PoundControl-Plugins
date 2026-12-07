const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const key = crypto.createPrivateKey(process.env.CATALOG_SIGNING_KEY);
const publicKey = crypto.createPublicKey(key).export({ format: "jwk" });
if (publicKey.x !== fs.readFileSync("public.key", "utf8").trim()) {
  throw new Error("Signing key differs from pinned public key");
}

fs.mkdirSync("dist", { recursive: true });

for (const file of ["catalog.json", "iconpacks.json"]) {
  const payload = fs.readFileSync(file);
  JSON.parse(payload);
  const signature = crypto.sign(null, payload, key);
  fs.writeFileSync(
    path.join("dist", file),
    JSON.stringify({
      payload: payload.toString("base64"),
      signature: signature.toString("base64"),
    }) + "\n"
  );
}
