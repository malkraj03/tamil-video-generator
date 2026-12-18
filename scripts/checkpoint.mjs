import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
const { DefaultArtifactClient } = await import(pathToFileURL(
  join(process.env.NODE_PATH, '@actions/artifact/lib/artifact.js')));
const [dir, name] = process.argv.slice(2);
const client = new DefaultArtifactClient();
if (dir === '--check') {
  if (typeof client.uploadArtifact !== 'function') process.exitCode = 1;
} else {
  const { id } = await client.uploadArtifact(name, readdirSync(dir).map(f => join(dir, f)), dir,
    { retentionDays: 14, compressionLevel: 0 });
  console.log(id);
}
