const assert = require("node:assert/strict");
const examples = require("../website/examples.js");
assert.equal(examples.length, 3);
for (const example of examples) {
  const { original, repaired, tests } = example;
  const before = tests.map(
    ([, args, expected]) =>
      JSON.stringify(original(...args)) === JSON.stringify(expected),
  );
  assert.deepEqual(before, [false, false, true], example.path);
  for (const [, args, expected] of tests) {
    assert.deepEqual(repaired(...args), expected, example.path);
  }
  const lines = (fn) => fn.toString().split("\n");
  const next = lines(repaired);
  assert.equal(lines(original).length, next.length);
  assert.equal(lines(original).filter((line, i) => line !== next[i]).length, 1);
  console.log(example.path, "reproduced and verified");
}
