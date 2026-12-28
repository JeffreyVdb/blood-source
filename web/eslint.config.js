import solid from 'eslint-plugin-solid/configs/v2';
import tseslint from 'typescript-eslint';

/** HTML from somebody else runs scripts. Only `<Rendered>` may put any into a page. */
const NO_HTML = 'Everything is text. HTML from the server goes through <Rendered>.';
/** The content policy of the server forbids them, and the browser ignores them. */
const NO_STYLE = 'Inline styles are not allowed. Use a class, or setProperty in a ref.';

/** Other languages come later, so what depends on one is in one file. */
const ONE_LANGUAGE = 'Numbers, dates and the language are up to src/app/language.ts.';

/** Words that a translator could not reach. A single letter, a key or a sign is none. */
const NO_WORDS = 'Texts are in locales/en-GB.po. See locales/README.md.';
const WORDS = '/\\p{L}{2}/u';
/** Attributes and properties that people read or hear. */
const SAID =
  '/^(title|alt|placeholder|label|aria-label|aria-description|aria-roledescription|aria-valuetext|hint|about|words|text|action|saved|heading|explain|group)$/';

export default tseslint.config(
  { ignores: ['dist', 'src/texts'] },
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
        { selector: `JSXText[value=${WORDS}]`, message: NO_WORDS },
        {
          selector: `:matches(JSXElement, JSXFragment) > JSXExpressionContainer > :matches(Literal[value=${WORDS}], TemplateLiteral)`,
          message: NO_WORDS,
        },
        {
          selector: `:matches(JSXElement, JSXFragment) > JSXExpressionContainer > :matches(ConditionalExpression, LogicalExpression) > Literal[value=${WORDS}]`,
          message: NO_WORDS,
        },
        {
          selector: `JSXAttribute[name.name=${SAID}] Literal[value=/\\p{L}{2}.* |^\\p{Lu}\\p{Ll}/u]`,
          message: NO_WORDS,
        },
        {
          selector: `Property[key.name=${SAID}] > Literal[value=/\\p{L}{2}.* |^\\p{Lu}\\p{Ll}/u]`,
          message: NO_WORDS,
        },
        {
          selector: `:matches(JSXAttribute[name.name=${SAID}], Property[key.name=${SAID}]) TemplateElement[value.raw=/\\p{L}{2}/u]`,
          message: NO_WORDS,
        },
      ],
    },
  },
  {
    files: ['src/app/language.ts', 'src/app/duration.ts'],
    rules: { 'no-restricted-syntax': 'off' },
  },
);
