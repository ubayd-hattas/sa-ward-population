import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { flattenSegments } from '../scripts/flatten-segments-lib.mjs'

let out: string

function put(relative: string, text: string): void {
  const file = path.join(out, relative)
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text)
}

beforeEach(() => {
  out = fs.mkdtempSync(path.join(os.tmpdir(), 'flatten-out-'))
})

afterEach(() => {
  fs.rmSync(out, { recursive: true, force: true })
})

describe('flattenSegments', () => {
  it('gives nested preload files the dotted name the client asks for', () => {
    put('map/__next.map/__PAGE__.txt', 'map page')
    put('a/b/__next.a/b/__PAGE__.txt', 'deep page')
    put('map/index.html', 'html')
    expect(flattenSegments(out)).toEqual(['a/b/__next.a.b.__PAGE__.txt', 'map/__next.map.__PAGE__.txt'])
    expect(fs.readFileSync(path.join(out, 'map/__next.map.__PAGE__.txt'), 'utf-8')).toBe('map page')
    expect(fs.existsSync(path.join(out, 'map/__next.map'))).toBe(false)
    expect(fs.existsSync(path.join(out, 'map/index.html'))).toBe(true)
  })

  it('leaves an export that already has the dotted names alone', () => {
    put('map/__next.map.__PAGE__.txt', 'map page')
    put('__next._tree.txt', 'tree')
    expect(flattenSegments(out)).toEqual([])
    expect(fs.readFileSync(path.join(out, 'map/__next.map.__PAGE__.txt'), 'utf-8')).toBe('map page')
  })

  it('stops rather than overwrite a file', () => {
    put('map/__next.map/__PAGE__.txt', 'nested')
    put('map/__next.map.__PAGE__.txt', 'dotted')
    expect(() => flattenSegments(out)).toThrow(/already exists/)
  })
})
