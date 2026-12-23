/** Passes one question from the browser on to the test that is running, and the answer back. */
const chunks = [];
process.stdin.on("data", (chunk) => {
    chunks.push(chunk);
    const all = Buffer.concat(chunks);
    if (all.length < 4 || all.length < 4 + all.readUInt32LE(0)) return;
    void answer(all.subarray(4, 4 + all.readUInt32LE(0)));
});

async function answer(question) {
    const response = await fetch(`http://127.0.0.1:${process.argv[2]}/`, { method: "POST", body: question });
    const body = Buffer.from(await response.text());
    const length = Buffer.alloc(4);
    length.writeUInt32LE(body.length);
    process.stdout.write(Buffer.concat([length, body]), () => process.exit(0));
}
