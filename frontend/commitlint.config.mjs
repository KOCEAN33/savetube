export default {
  extends: ['@commitlint/config-conventional'],
  // The default skips `Revert "..."`, a header semantic-release cannot read, so a revert alone would release nothing.
  defaultIgnores: false,
  rules: {
    'type-enum': [2, 'always', ['feat', 'fix', 'perf', 'build', 'chore', 'ci', 'docs', 'style', 'refactor', 'test']],
  },
};
