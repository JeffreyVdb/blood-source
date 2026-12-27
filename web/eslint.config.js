import solid from 'eslint-plugin-solid/configs/v2';
import tseslint from 'typescript-eslint';

/** HTML from somebody else runs scripts. Only `<Rendered>` may put any into a page. */
const NO_HTML = 'Everything is text. HTML from the server goes through <Rendered>.';
/** The content policy of the server forbids them, and the browser ignores them. */
const NO_STYLE = 'Inline styles are not allowed. Use a class, or setProperty in a ref.';

/** Other languages come later, so what depends on one is in one file. */
const ONE_LANGUAGE = 'Numbers, dates and the language are up to src/app/language.ts.';

export default tseslint.config(
  { ignores: ['dist'] },
  tseslint.configs.recommended,
  { files: ['**/*.{ts,tsx}'], ...solid },
  {
    files: ['src/**/*.{ts,tsx}'],
    ignores: ['src/**/*.test.{ts,tsx}'],
    rules: {
      'no-restricted-syntax': [
        'error',
        { selector: 'JSXAttribute[name.name=/^(innerHTML|outerHTML|srcdoc)$/i]', message: NO_HTML },
        { selector: 'JSXNamespacedName[name.name=/HTML$/]', message: NO_HTML },
        {
          selector:
            'MemberExpression[property.name=/^(innerHTML|outerHTML|insertAdjacentHTML|setHTMLUnsafe|createContextualFragment|write|writeln|parseFromString)$/]',
          message: NO_HTML,
        },
        { selector: 'JSXAttribute[name.name="style"]', message: NO_STYLE },
        {
          selector: 'MemberExpression[property.name=/^(toLocale.*String|localeCompare)$/]',
          message: ONE_LANGUAGE,
        },
        { selector: 'NewExpression[callee.object.name="Intl"]', message: ONE_LANGUAGE },
      ],
    },
  },
  {
    files: ['src/app/language.ts'],
    rules: { 'no-restricted-syntax': 'off' },
  },
);
