// Next's client asks for a page's preload file as map/__next.map.__PAGE__.txt. On Windows the
// export (seen in Next 16.4.6) splits only on "/" when it builds that name, so the file lands in
// a folder instead: map/__next.map/__PAGE__.txt, and every preload answers 404. This moves such
// files to the name the client asks for. On Linux there is nothing to move.
import fs from 'node:fs'
import path from 'node:path'

/** @param {string} outDir @returns {string[]} the files written, relative to outDir */
export function flattenSegments(outDir) {
  const written = []
  const entries = fs.readdirSync(outDir, { recursive: true, withFileTypes: true })
  const roots = entries.filter(
    (entry) =>
      entry.isDirectory() &&
      entry.name.startsWith('__next.') &&
      !path.relative(outDir, entry.parentPath).split(path.sep).some((part) => part.startsWith('__next.')),
  )
  for (const root of roots) {
    const folder = path.join(root.parentPath, root.name)
    for (const entry of fs.readdirSync(folder, { recursive: true, withFileTypes: true })) {
      if (!entry.isFile()) continue
      const source = path.join(entry.parentPath, entry.name)
      const target = path.join(root.parentPath, path.relative(root.parentPath, source).split(path.sep).join('.'))
      if (fs.existsSync(target)) throw new Error(`flatten-segments: ${target} already exists`)
      fs.renameSync(source, target)
      written.push(path.relative(outDir, target).split(path.sep).join('/'))
    }
    fs.rmSync(folder, { recursive: true })
  }
  return written.sort()
}
