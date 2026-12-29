const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')

const source = fs.readFileSync('watch.js', 'utf8')
const guide = source.slice(source.indexOf('function externalPath('), source.indexOf('function rank('))
const externalPath = vm.runInNewContext(`${guide}; externalPath`)
const highs = [10,11,12,13,12,11,10,9,8,9,10,11,12,14]
const bars = highs.map((high, i) => [i * 300, high - .5, high, high - 1, high - .5])

assert.equal(externalPath(bars.slice(0, 13)).length, 0,
  'an unbroken confirmed range must not draw an external path')
const path = externalPath(bars)
assert.deepEqual(Array.from(path, p => p.label), ['L', 'H'])
assert.equal(path[0].time, 8 * 300)
assert.equal(path[1].time, 13 * 300)
console.log('CRT external path guide: confirmed range break only')
