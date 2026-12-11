import { readFile } from 'node:fs/promises';
import { Dialect, LocalLinter } from 'harper.js';
import { binaryInlined } from 'harper.js/binaryInlined';

const essays = JSON.parse(await readFile(process.argv[2], 'utf8'));
const linter = new LocalLinter({ binary: binaryInlined, dialect: Dialect.American });
try {
  for (const { key, text } of essays) {
    const organized = await linter.organizedLints(text);
    const issues = Object.entries(organized).flatMap(([rule, lints]) => lints.map(lint => {
      const { start, end } = lint.span();
      return { rule, kind: lint.lint_kind(), start, end, message: lint.message() };
    }));
    console.log(JSON.stringify({ key, issues }));
  }
} finally {
  await linter.dispose();
}
