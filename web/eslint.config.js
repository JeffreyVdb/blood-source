import solid from 'eslint-plugin-solid/configs/v2';
import tseslint from 'typescript-eslint';

/** HTML from somebody else runs scripts. Only `<Rendered>` may put any into a page. */
const NO_HTML = 'Everything is text. HTML from the server goes through <Rendered>.';
/** The content policy of the server forbids them, and the browser ignores them. */
const NO_STYLE = 'Inline styles are not allowed. Use a class, or setProperty in a ref.';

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
      ],
    },
  },
);
