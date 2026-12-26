"use strict";
// Each example has an independent expected result and two fixed implementations.
// Display the same functions we execute. No user source or dynamic evaluation.
const examples = [
  {
    path: "src/pricing.js",
    title: "Discount applied as a flat amount",
    reason: "The new calculation subtracts the percentage directly from the price. A 20% discount on $200 should save $40.",
    fix: "Scale the discount by the price before subtracting it.",
    original: function total(price, percent) {
      const savings = percent;
      return price - savings;
    },
    repaired: function total(price, percent) {
      const savings = price * percent / 100;
      return price - savings;
    },
    tests: [["$200 · 20% off",[200,20],160],["$80 · 25% off",[80,25],60],["$100 · 10% off",[100,10],90]]
  },
  {
    path:"src/callbacks.js",
    title:"Callbacks share the last value",
    reason:"Every callback reads the same variable after the loop finishes. Earlier items are lost.",
    fix:"Use a block-scoped binding so each callback retains its own item.",
    original: function collect(items) {
      const callbacks = [];
      for (var item of items) {
        callbacks.push(() => item);
      }
      return callbacks.map(fn => fn());
    },
    repaired: function collect(items) {
      const callbacks = [];
      for (let item of items) {
        callbacks.push(() => item);
      }
      return callbacks.map(fn => fn());
    },
    tests:[["Three items",[[1,2,3]],[1,2,3]],["Two items",[[4,5]],[4,5]],["One item",[[7]],[7]]]
  },
  {
    path:"src/validation.js",
    title:"Booleans pass the number check",
    reason:"Numeric conversion turns true into 1. This field should accept only finite numbers.",
    fix:"Check the original value without coercing it to a number.",
    original: function validAmount(value) {
      return Number.isFinite(Number(value));
    },
    repaired: function validAmount(value) {
      return Number.isFinite(value);
    },
    tests:[["Boolean · true",[true],false],["Empty string",[""],false],["Number · 42",[42],true]]
  }
];

if (typeof module !== "undefined") module.exports = examples;
