/** A contract that lets a known mistake pass proves nothing by being kept. */

import { expect, it } from "vitest";
import { BUGS } from "./bugs";
import { contract, misled, misread, type Port, tell } from "./contract";

/** A copy of the port with one mistake in it. */
async function spoiled(bug: string): Promise<Port> {
    const modules = ["relay", "meeting", "wire"].map(
        (name): Promise<object> =>
            import(/* @vite-ignore */ `../src/${name}.ts?bug=${encodeURIComponent(bug)}`),
    );
    return Object.assign({}, ...(await Promise.all(modules))) as Port;
}

/** Everything in the contract that goes differently with this port. */
function* differences(port: Port): Iterable<string> {
    yield* misread(port);
    if (misled(port) !== null) {
        yield "the meeting";
    }
    for (const told of contract.relay) {
        if (tell(told, port, true) !== null) {
            yield told.story.name;
        }
    }
}

it("finds nothing wrong with a copy that has no mistake in it", async () => {
    expect([...differences(await spoiled("nothing"))]).toEqual([]);
});

it.each(Object.keys(BUGS))("notices when %s", async (bug) => {
    const [first] = differences(await spoiled(bug));
    expect(first).toBeDefined();
});
